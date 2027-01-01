"""DS3231M/DS3231/DS3232 on I2C0, or the RP2040 RTC on boards without one."""

import errno
import time

from config import PIN_RTC_INT, PIN_RTC_SCL, PIN_RTC_SDA, RTC_I2C_ADDR, RTC_I2C_ID

_OSF = 0x80
_ALARM_FLAGS = 0x03
_MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
_MONTH_START = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)


def _ticks_diff(a, b):
    return time.ticks_diff(a, b) if hasattr(time, "ticks_diff") else a - b


def _valid_datetime(dt):
    """Check the phone's Monday-based calendar, also used for both RTCs."""
    if not isinstance(dt, (tuple, list)) or len(dt) != 7:
        return False
    for value in dt:
        if type(value) is not int:
            return False
    year, month, day, wday, hour, minute, sec = dt
    if not (2025 <= year <= 2099 and 1 <= month <= 12):
        return False
    if not (0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= sec <= 59):
        return False
    leap = year % 4 == 0  # Supported years do not include 2100.
    if not 1 <= day <= _MONTH_DAYS[month - 1] + (month == 2 and leap):
        return False
    # 2000-01-01 was a Saturday. A mismatched weekday would misfire weekly timers.
    years = year - 2000
    days = 365 * years + (years + 3) // 4 + _MONTH_START[month - 1] + day - 1
    if month > 2 and leap:
        days += 1
    return wday == (5 + days) % 7


def bcd_to_int(b):
    if (b & 0x0F) > 9 or b > 0x99:
        raise ValueError("Invalid RTC BCD")
    return ((b >> 4) * 10) + (b & 0x0F)


def int_to_bcd(val):
    return ((val // 10) << 4) | (val % 10)


def encode_ds323x_time(dt):
    """Encode (year, month, day, wday_0_mon, hour, minute, sec) into 7 DS323x BCD bytes."""
    year, month, day, wday, hour, minute, sec = dt
    return bytes([
        int_to_bcd(sec),
        int_to_bcd(minute),
        int_to_bcd(hour),
        wday + 1,
        int_to_bcd(day),
        int_to_bcd(month),
        int_to_bcd(year - 2000),
    ])


def _decode_time(raw):
    # Keep reserved and century bits visible so out-of-range fields fail validation.
    sec, minute, hour, wday, day, month, year = raw
    if hour & 0x40:
        hour12 = bcd_to_int(hour & 0x1F)
        if hour & 0x80 or not 1 <= hour12 <= 12:
            raise ValueError("Invalid 12-hour RTC value")
        hour = hour12 % 12 + (12 if hour & 0x20 else 0)
    else:
        hour = bcd_to_int(hour)
    dt = (
        2000 + bcd_to_int(year), bcd_to_int(month), bcd_to_int(day),
        wday - 1, hour, bcd_to_int(minute), bcd_to_int(sec),
    )
    if not _valid_datetime(dt):
        raise ValueError("Invalid RTC date or time")
    return dt


def _temperature(raw):
    msb = raw[0] - 256 if raw[0] >= 128 else raw[0]
    return msb + (raw[1] >> 6) * 0.25


def decode_ds323x_regs(time_7b, status_b, temp_2b):
    """Decode DS323x time, status and temperature registers."""
    return {
        "datetime": _decode_time(time_7b),
        "osf": bool(status_b & _OSF),
        "temp_c": _temperature(temp_2b),
    }


class RtcClock:
    """Supply wall time only after valid battery-backed startup or verified sync."""

    def __init__(self):
        self.i2c_id = RTC_I2C_ID
        self.sda_pin = PIN_RTC_SDA
        self.scl_pin = PIN_RTC_SCL
        self.int_pin = PIN_RTC_INT
        self.addr = RTC_I2C_ADDR
        self._i2c = None
        self._rtc = None
        self._has_external = False
        self._cached_dt = None
        self._last_read_ms = None

    @property
    def has_external_rtc(self):
        return self._has_external

    @property
    def synced(self):
        return self._cached_dt is not None

    def _probe_external(self):
        # RP2 uses SoftI2C for address-only writes. Unlike scan(), this exposes
        # ENODEV (address NACK) separately from ETIMEDOUT and other bus faults.
        try:
            self._i2c.writeto(self.addr, b"")
        except OSError as exc:
            if not self._has_external and exc.args and exc.args[0] == errno.ENODEV:
                return
            raise
        # Once acknowledged, a missing RTC is a fault for the rest of this boot.
        self._has_external = True

    def _start_external(self):
        # EOSC=0 keeps time on battery. INTCN=1, alarm interrupts disabled.
        self._i2c.writeto_mem(self.addr, 0x0E, b"\x04")
        control = self._i2c.readfrom_mem(self.addr, 0x0E, 1)[0]
        if control & 0x87 != 0x04:
            raise ValueError("RTC control readback mismatch")

    def _read_external(self):
        raw = self._i2c.readfrom_mem(self.addr, 0x00, 7)
        status = self._i2c.readfrom_mem(self.addr, 0x0F, 1)[0]
        return _decode_time(raw), status

    def _set_internal(self, dt):
        self._rtc.datetime(dt + (0,))
        # RP2040 can take up to three RTC clock cycles to reflect the write.
        if hasattr(time, "sleep_us"):
            time.sleep_us(100)
        if self._rtc.datetime()[:7] != dt:
            raise ValueError("Internal RTC readback mismatch")

    def detect(self):
        """Report external presence separately from whether its time is trusted."""
        self._cached_dt = None
        self._last_read_ms = None
        self._rtc = None
        try:
            from machine import I2C, Pin, RTC

            # Allow the external clock supply and bus pull-ups to settle.
            if hasattr(time, "sleep_ms"):
                time.sleep_ms(50)  # about five nominal RC time constants
            Pin(self.sda_pin, Pin.IN, Pin.PULL_UP)
            Pin(self.scl_pin, Pin.IN, Pin.PULL_UP)
            Pin(self.int_pin, Pin.IN, Pin.PULL_UP)
            self._i2c = I2C(self.i2c_id, sda=Pin(self.sda_pin), scl=Pin(self.scl_pin), freq=100000)
            self._probe_external()
            self._rtc = RTC()
            if self._has_external:
                self._start_external()
                dt, status = self._read_external()
                if not status & _OSF:
                    self._set_internal(dt)
                    self._cached_dt = dt
        except Exception:
            # A responding device with invalid registers still needs external sync.
            self._cached_dt = None
        return self._has_external

    def get_datetime(self, now_ms=None):
        """Return trusted (Y, M, D, W_0_mon, h, m, s), or None until resynced."""
        if not self.synced:
            return None
        if now_ms is not None and self._last_read_ms is not None:
            if 0 <= _ticks_diff(now_ms, self._last_read_ms) < 1000:
                return self._cached_dt
        self._last_read_ms = now_ms
        try:
            if self._has_external:
                dt, status = self._read_external()
                self._cached_dt = None if status & _OSF else dt
            else:
                dt = self._rtc.datetime()[:7]
                self._cached_dt = dt if _valid_datetime(dt) else None
        except Exception:
            # A cached or mirrored clock cannot establish continuity after a fault.
            self._cached_dt = None
        return self._cached_dt

    def set_datetime(self, dt):
        """Reject bad input without touching a working clock. Verify all writes."""
        if not _valid_datetime(dt):
            return False
        if self._rtc is None:
            # Retry a failed startup probe only on an explicit sync request.
            self.detect()
            if self._rtc is None:
                return False
        dt = tuple(dt)
        self._cached_dt = None
        self._last_read_ms = None
        try:
            # A late-starting external clock may have missed the boot probe.
            self._probe_external()
            if self._has_external:
                self._start_external()
                self._i2c.writeto_mem(self.addr, 0x00, encode_ds323x_time(dt))
                actual, status = self._read_external()
                if actual != dt:
                    return False
            self._set_internal(dt)
            if self._has_external and status & _OSF:
                # Only acknowledge oscillator loss after both clocks match the phone.
                self._i2c.writeto_mem(self.addr, 0x0F, bytes([status & ~_OSF]))
                if self._i2c.readfrom_mem(self.addr, 0x0F, 1)[0] & _OSF:
                    return False
        except Exception:
            return False
        self._cached_dt = dt
        return True

    def read_temperature_c(self):
        """Return ambient temperature in °C from DS323x, or None if absent."""
        if not self._has_external:
            return None
        try:
            return _temperature(self._i2c.readfrom_mem(self.addr, 0x11, 2))
        except Exception:
            return None

    def clear_alarm(self):
        """Clear only A1F/A2F, preserving oscillator loss and other status bits."""
        if not self._has_external:
            return
        try:
            status = self._i2c.readfrom_mem(self.addr, 0x0F, 1)[0]
            if status & _OSF:
                self._cached_dt = None
            if status & _ALARM_FLAGS:
                self._i2c.writeto_mem(self.addr, 0x0F, bytes([status & ~_ALARM_FLAGS]))
        except Exception:
            self._cached_dt = None

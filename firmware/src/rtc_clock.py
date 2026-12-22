"""Dual-compatible RTC driver (DS3231/DS3232 I2C0 + RP2040 internal fallback)."""

from config import PIN_RTC_INT, PIN_RTC_SCL, PIN_RTC_SDA, RTC_I2C_ADDR, RTC_I2C_ID


def _ticks_diff(a, b):
    try:
        import time

        if hasattr(time, "ticks_diff"):
            return time.ticks_diff(a, b)
    except ImportError:
        pass
    return a - b


def bcd_to_int(b):
    return ((b >> 4) * 10) + (b & 0x0F)


def int_to_bcd(val):
    return ((val // 10) << 4) | (val % 10)


def encode_ds323x_time(dt):
    """Encode (year, month, day, wday_0_mon, hour, minute, sec) into 7 DS323x BCD bytes."""
    year, month, day, wday, hour, minute, sec = dt
    return bytes([
        int_to_bcd(sec) & 0x7F,
        int_to_bcd(minute) & 0x7F,
        int_to_bcd(hour) & 0x3F,
        ((int(wday) % 7) + 1) & 0x07,
        int_to_bcd(day) & 0x3F,
        int_to_bcd(month) & 0x1F,
        int_to_bcd(max(0, int(year) - 2000)) & 0xFF,
    ])


def decode_ds323x_regs(time_7b, status_b, temp_2b):
    """Decode DS3231/DS3232 time (0x00..0x06), status (0x0F), and temperature (0x11..0x12)."""
    sec = bcd_to_int(time_7b[0] & 0x7F)
    minute = bcd_to_int(time_7b[1] & 0x7F)
    hour_raw = time_7b[2]
    if hour_raw & 0x40:
        hour = bcd_to_int(hour_raw & 0x1F)
        if hour_raw & 0x20:
            if hour < 12:
                hour += 12
        elif hour == 12:
            hour = 0
    else:
        hour = bcd_to_int(hour_raw & 0x3F)
    raw_wday = bcd_to_int(time_7b[3] & 0x07)
    wday = (raw_wday - 1) % 7 if raw_wday >= 1 else 0
    day = bcd_to_int(time_7b[4] & 0x3F)
    month = bcd_to_int(time_7b[5] & 0x1F)
    year = 2000 + bcd_to_int(time_7b[6])

    osf = bool(status_b & 0x80)
    msb = temp_2b[0] - 256 if temp_2b[0] >= 128 else temp_2b[0]
    temp_c = round(msb + (temp_2b[1] >> 6) * 0.25, 2)
    return {
        "datetime": (year, month, day, wday, hour, minute, sec),
        "osf": osf,
        "temp_c": temp_c,
    }


class RtcClock:
    """Manages timekeeping, hardware initialization, and optional DS323x temperature read."""

    def __init__(self):
        self.i2c_id = RTC_I2C_ID
        self.sda_pin = PIN_RTC_SDA
        self.scl_pin = PIN_RTC_SCL
        self.int_pin = PIN_RTC_INT
        self.addr = RTC_I2C_ADDR
        self._i2c = None
        self._rtc = None
        self._has_external = False
        self.synced = False
        self._cached_dt = (2026, 1, 1, 3, 0, 0, 0)
        self._last_read_ms = -2000

    @property
    def has_external_rtc(self):
        return self._has_external

    def detect(self):
        """Probe I2C0 for 0x68; use external DS3231/DS3232 or fall back to machine.RTC."""
        try:
            from machine import I2C, Pin, RTC

            self._rtc = RTC()
            Pin(self.sda_pin, Pin.IN, Pin.PULL_UP)
            Pin(self.scl_pin, Pin.IN, Pin.PULL_UP)
            Pin(self.int_pin, Pin.IN, Pin.PULL_UP)
            self._i2c = I2C(self.i2c_id, sda=Pin(self.sda_pin), scl=Pin(self.scl_pin), freq=100000)
            addrs = self._i2c.scan()
            if self.addr in addrs:
                self._has_external = True
                t7 = self._i2c.readfrom_mem(self.addr, 0x00, 7)
                st = self._i2c.readfrom_mem(self.addr, 0x0F, 1)[0]
                tp = self._i2c.readfrom_mem(self.addr, 0x11, 2)
                dec = decode_ds323x_regs(t7, st, tp)
                # Ensure oscillator running (~EOSC=0), INTCN=1, clear stale flags
                self._i2c.writeto_mem(self.addr, 0x0E, bytes([0x04]))
                self._i2c.writeto_mem(self.addr, 0x0F, bytes([0x00]))
                dt = dec["datetime"]
                if not dec["osf"] and dt[0] >= 2025:
                    self._rtc.datetime((dt[0], dt[1], dt[2], dt[3], dt[4], dt[5], dt[6], 0))
                    self._cached_dt = dt
                    self.synced = True
                else:
                    self.synced = False
                return True
        except Exception:
            self._has_external = False
        self._has_external = False
        return False

    def get_datetime(self, now_ms=None):
        """Return current (year, month, day, weekday_0_mon, hour, minute, second)."""
        if now_ms is not None and _ticks_diff(now_ms, self._last_read_ms) < 1000:
            return self._cached_dt
        if now_ms is not None:
            self._last_read_ms = now_ms

        if self._has_external and self._i2c is not None:
            try:
                t7 = self._i2c.readfrom_mem(self.addr, 0x00, 7)
                st = self._i2c.readfrom_mem(self.addr, 0x0F, 1)[0]
                tp = self._i2c.readfrom_mem(self.addr, 0x11, 2)
                self._cached_dt = decode_ds323x_regs(t7, st, tp)["datetime"]
                return self._cached_dt
            except Exception:
                pass

        if self._rtc is not None:
            try:
                r = self._rtc.datetime()
                self._cached_dt = (r[0], r[1], r[2], r[3], r[4], r[5], r[6])
                return self._cached_dt
            except Exception:
                pass

        return self._cached_dt

    def set_datetime(self, dt):
        """Synchronize time from phone tuple (Y, M, D, W_0_mon, h, m, s)."""
        if not isinstance(dt, (list, tuple)) or len(dt) < 7:
            return False
        year = max(2025, min(2099, int(dt[0])))
        month = max(1, min(12, int(dt[1])))
        day = max(1, min(31, int(dt[2])))
        wday = int(dt[3]) % 7
        hour = max(0, min(23, int(dt[4])))
        minute = max(0, min(59, int(dt[5])))
        sec = max(0, min(59, int(dt[6])))
        norm = (year, month, day, wday, hour, minute, sec)

        if self._has_external and self._i2c is not None:
            try:
                self._i2c.writeto_mem(self.addr, 0x00, encode_ds323x_time(norm))
                self._i2c.writeto_mem(self.addr, 0x0E, bytes([0x04]))
                self._i2c.writeto_mem(self.addr, 0x0F, bytes([0x00]))
            except Exception:
                pass

        if self._rtc is not None:
            try:
                self._rtc.datetime((year, month, day, wday, hour, minute, sec, 0))
            except Exception:
                pass

        self._cached_dt = norm
        self._last_read_ms = -2000
        self.synced = True
        return True

    def read_temperature_c(self):
        """Return ambient temperature in °C from DS323x, or None if absent."""
        if not self._has_external or self._i2c is None:
            return None
        try:
            tp = self._i2c.readfrom_mem(self.addr, 0x11, 2)
            msb = tp[0] - 256 if tp[0] >= 128 else tp[0]
            return round(msb + (tp[1] >> 6) * 0.25, 2)
        except Exception:
            return None

    def clear_alarm(self):
        """Clear latched DS323x alarm flags (A1F/A2F)."""
        if self._has_external and self._i2c is not None:
            try:
                self._i2c.writeto_mem(self.addr, 0x0F, bytes([0x00]))
            except Exception:
                pass

"""Dual-compatible RTC driver skeleton (DS3231/DS3232 I2C + RP2040 internal fallback)."""

from config import PIN_RTC_INT, PIN_RTC_SCL, PIN_RTC_SDA, RTC_I2C_ADDR, RTC_I2C_ID


class RtcClock:
    """Manages timekeeping, hardware alarm wake-up, and optional DS323x temperature read."""

    def __init__(self):
        self.i2c_id = RTC_I2C_ID
        self.sda_pin = PIN_RTC_SDA
        self.scl_pin = PIN_RTC_SCL
        self.int_pin = PIN_RTC_INT
        self.addr = RTC_I2C_ADDR
        self._has_external = False
        self.synced = False

    @property
    def has_external_rtc(self):
        """Return True if an external DS3231/DS3232 (0x68) was detected on I2C0."""
        return self._has_external

    def detect(self):
        """Probe I2C0 for 0x68; use external DS3231/DS3232 or fall back to machine.RTC."""
        # TODO: Scan I2C0, verify 0x68, clear OSF/alarm flags, configure INTCN=1 on GP5.
        self._has_external = False
        return self._has_external

    def get_datetime(self):
        """Return current (year, month, day, weekday, hour, minute, second)."""
        # TODO: Read BCD registers 0x00..0x06 from DS323x or machine.RTC().datetime().
        return (2026, 1, 1, 0, 0, 0, 0)

    def set_datetime(self, dt):
        """Synchronize time from phone tuple (year, month, day, weekday, hour, minute, second)."""
        # TODO: Write both DS323x (if present) and RP2040 internal machine.RTC, mark synced=True.
        _ = dt
        self.synced = True

    def read_temperature_c(self):
        """Return ambient temperature in °C from DS323x (0.25°C step), or None if absent."""
        # TODO: Read DS3231/DS3232 registers 0x11..0x12 when _has_external is True.
        return None

    def set_wake_alarm(self, target_dt):
        """Arm wake-up alarm on DS323x Alarm1 (INT low on GP5) or internal schedule."""
        # TODO: Program Alarm1 registers 0x07..0x0A + enable A1IE/INTCN on external RTC.
        _ = target_dt

    def clear_alarm(self):
        """Clear latched DS323x alarm flags (A1F/A2F) so INT returns HIGH."""
        # TODO: Clear status register 0x0F bits [1:0] and disable unused alarm bits.
        pass

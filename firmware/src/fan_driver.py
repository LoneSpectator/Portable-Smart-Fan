"""4-wire 12cm PWM fan hardware driver (25 kHz PWM, 12V MOSFET, TACH, stall detect)."""

from config import PIN_FAN_PWR_EN, PIN_FAN_PWM, PIN_FAN_TACH, PWM_FREQ_HZ


def _ticks_diff(a, b):
    try:
        import time

        if hasattr(time, "ticks_diff"):
            return time.ticks_diff(a, b)
    except ImportError:
        pass
    return a - b


def map_logical_to_pwm(logical_pct, fan_profile):
    """Map normalized logical speed (0..100%) to hardware PWM duty using FanProfile."""
    pct = max(0.0, min(100.0, float(logical_pct)))
    if pct <= 0.5:
        return 0.0
    min_pwm = float(fan_profile.get("minPwm", 20))
    max_pwm = float(fan_profile.get("maxPwm", 100))
    if max_pwm < min_pwm:
        max_pwm = min_pwm
    if pct <= 1.0:
        return round(min_pwm, 2)
    duty = min_pwm + ((pct - 1.0) / 99.0) * (max_pwm - min_pwm)
    return round(max(min_pwm, min(max_pwm, duty)), 2)


class FanDriver:
    """Controls 25 kHz PWM, high-side 12V MOSFET switch, and TACH RPM measurement."""

    def __init__(self):
        self.pin_pwm = PIN_FAN_PWM
        self.pin_tach = PIN_FAN_TACH
        self.pin_pwr_en = PIN_FAN_PWR_EN
        self.pwm_freq = PWM_FREQ_HZ
        self._ppr = 2
        self._invert = False

        self._pwr = None
        self._pwm = None
        self._tach = None
        self._pulse_count = 0
        self._last_rpm_ms = 0
        self._rpm = 0

        self._prev_target_pwm = 0.0
        self._kick_until_ms = 0
        self._stall_since_ms = None
        self._stalled = False
        self.power_enabled = False
        self.last_pwm = 0.0

    def init_hardware(self, fan_profile=None):
        """Initialize RP2040 PWM, MOSFET enable, and TACH IRQ safely parked OFF."""
        from machine import PWM, Pin

        self._pwr = Pin(self.pin_pwr_en, Pin.OUT, value=0)
        self._pwm = PWM(Pin(self.pin_pwm))
        self._pwm.freq(self.pwm_freq)
        self._pwm.duty_u16(0)
        # Rely on the external TACH pull-up, which can lose power in standby.
        self._tach = Pin(self.pin_tach, Pin.IN, pull=None)

        def _on_tach_fall(_pin):
            if self.power_enabled:  # Ignore the falling edge when GP4 turns off.
                self._pulse_count += 1

        self._tach.irq(trigger=Pin.IRQ_FALLING, handler=_on_tach_fall)
        if fan_profile:
            self.apply_profile(fan_profile)
        self.power_off()

    def apply_profile(self, fan_profile):
        """Update PWM frequency, pulses-per-rev, and polarity inversion from FanProfile."""
        self.pwm_freq = int(fan_profile.get("freq", PWM_FREQ_HZ))
        self._ppr = max(1, int(fan_profile.get("ppr", 2)))
        self._invert = bool(fan_profile.get("pwmInvert", False))
        if self._pwm is not None:
            self._pwm.freq(self.pwm_freq)

    def _write_hw(self, duty_pct, pwr_on):
        # With GP4 low always park GP2 low, independent of the running polarity.
        clamped = max(0.0, min(100.0, float(duty_pct))) if pwr_on else 0.0
        self.power_enabled = bool(pwr_on)
        self.last_pwm = clamped
        hw_duty = (100.0 - clamped) if self._invert and pwr_on else clamped
        u16 = int(hw_duty * 65535.0 / 100.0)
        if self._pwr is not None:
            self._pwr.value(1 if self.power_enabled else 0)
        if self._pwm is not None:
            self._pwm.duty_u16(u16)

    def power_off(self):
        """Immediately cut 12V MOSFET and drive PWM duty to 0%."""
        self._prev_target_pwm = 0.0
        self._kick_until_ms = 0
        self._stall_since_ms = None
        self._stalled = False
        self._write_hw(0.0, False)

    def set_logical_speed(self, logical_pct, fan_profile, now_ms):
        """Apply logical wind speed (0..100%) with deadband mapping, kickstart & stopCut."""
        target = map_logical_to_pwm(logical_pct, fan_profile)
        stop_cut = bool(fan_profile.get("stopCut", False))

        if target <= 0.0:
            self._prev_target_pwm = 0.0
            self._kick_until_ms = 0
            self._stall_since_ms = None
            self._stalled = False
            # stopCut=True cuts 12V MOSFET; stopCut=False keeps 12V ON with 0% PWM
            self._write_hw(0.0, not stop_cut)
            return 0.0

        kick_pct = float(fan_profile.get("kickPct", 35))
        kick_ms = int(fan_profile.get("kickMs", 250))
        if self._prev_target_pwm <= 0.0 and kick_ms > 0:
            self._kick_until_ms = now_ms + kick_ms

        applied = target
        if self._kick_until_ms and _ticks_diff(self._kick_until_ms, now_ms) > 0:
            applied = max(target, kick_pct)
        else:
            self._kick_until_ms = 0

        self._prev_target_pwm = target
        self._write_hw(applied, True)
        return applied

    def set_raw_pwm(self, duty_pct, force_power_on=True):
        """Directly drive raw PWM duty cycle (used by FanCalibrator during TACH sweeps)."""
        clamped = max(0.0, min(100.0, float(duty_pct)))
        self._prev_target_pwm = clamped
        self._kick_until_ms = 0
        self._write_hw(clamped, bool(force_power_on))

    def read_rpm(self, now_ms):
        """Return measured fan speed in RPM from falling-edge TACH IRQ counter (~500ms window)."""
        dt_ms = _ticks_diff(now_ms, self._last_rpm_ms)
        if dt_ms >= 500:
            pulses = self._pulse_count
            self._pulse_count = 0
            self._last_rpm_ms = now_ms
            if dt_ms > 0:
                self._rpm = int((pulses / float(self._ppr)) * (60000.0 / float(dt_ms)))
        if not self.power_enabled:
            return 0
        return self._rpm

    def detect_stall(self, target_pwm, rpm, now_ms, min_pwm=20):
        """Debounce blocked rotor alert over 2500ms when commanded PWM >= min_pwm and RPM == 0."""
        if not self.power_enabled or target_pwm < float(min_pwm) or rpm > 0:
            self._stall_since_ms = None
            self._stalled = False
            return False
        if self._stall_since_ms is None:
            self._stall_since_ms = now_ms
            return False
        if _ticks_diff(now_ms, self._stall_since_ms) >= 2500:
            self._stalled = True
        return self._stalled

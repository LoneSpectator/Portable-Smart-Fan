"""4-wire 12cm PWM fan hardware driver skeleton (25 kHz PWM, 12V MOSFET, TACH, stall detect)."""

from config import PIN_FAN_PWR_EN, PIN_FAN_PWM, PIN_FAN_TACH, PWM_FREQ_HZ


def map_logical_to_pwm(logical_pct, fan_profile):
    """Map normalized logical speed (0..100%) to hardware PWM duty using FanProfile."""
    # TODO: Return 0.0 when logical_pct <= 0.5; otherwise linearly map 1..100% -> [minPwm, maxPwm].
    _ = fan_profile
    return max(0.0, min(100.0, float(logical_pct)))


class FanDriver:
    """Controls 25 kHz PWM, >=2A high-side 12V MOSFET switch, and TACH RPM measurement."""

    def __init__(self):
        self.pin_pwm = PIN_FAN_PWM
        self.pin_tach = PIN_FAN_TACH
        self.pin_pwr_en = PIN_FAN_PWR_EN
        self.pwm_freq = PWM_FREQ_HZ

    def apply_profile(self, fan_profile):
        """Update PWM frequency, pulses-per-rev, and polarity inversion from FanProfile."""
        # TODO: Reconfigure hardware PWM frequency & inversion flag when profile changes.
        _ = fan_profile

    def set_logical_speed(self, logical_pct, fan_profile, now_ms):
        """Apply logical wind speed (0..100%) with FanProfile deadband mapping & MOSFET cutoff."""
        # TODO: Map logical_pct -> PWM duty, handle kickstart pulse and zeroStop ("pwm0" vs "mosfet").
        _ = (logical_pct, fan_profile, now_ms)
        return 0.0

    def set_raw_pwm(self, duty_pct, force_power_on=True):
        """Directly drive raw PWM duty cycle (used by FanCalibrator during TACH sweeps)."""
        # TODO: Set raw 25 kHz duty cycle and MOSFET power gate explicitly.
        _ = (duty_pct, force_power_on)

    def read_rpm(self, now_ms):
        """Return measured fan speed in RPM from falling-edge TACH IRQ counter."""
        # TODO: Compute RPM using fan_profile["ppr"] (default 2 pulses/rev).
        _ = now_ms
        return 0

    def detect_stall(self, target_pwm, rpm, now_ms):
        """Detect blocked rotor (effective PWM commanded while TACH stays at 0 RPM)."""
        # TODO: Debounce stall detection over ~2500 ms to match Noctua 1s/2-6s auto-restart cycle.
        _ = (target_pwm, rpm, now_ms)
        return False

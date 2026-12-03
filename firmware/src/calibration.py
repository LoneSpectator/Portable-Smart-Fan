"""TACH-based one-click fan auto-calibration state machine skeleton."""


class FanCalibrator:
    """Probes 0% PWM stop capability, minimum reliable PWM, and RPM curve via TACH."""

    def __init__(self, store):
        self.store = store
        self.is_running = False

    def start(self, now_ms):
        """Begin non-blocking calibration sweep."""
        # TODO: Initialize calibration steps:
        # 1. Test 0% PWM for ~3s (force MOSFET ON) -> zeroStop = "pwm0" if RPM==0 else "mosfet"
        # 2. Sweep 10% -> 100% PWM in 5% steps, dwell & sample stable RPM
        # 3. Record minPwm, maxRpm, rpmCurve and persist into store.state["fan"]
        _ = now_ms
        self.is_running = True

    def cancel(self):
        """Abort calibration early and restore normal mode output."""
        self.is_running = False

    def step(self, rpm, now_ms):
        """Advance calibration state machine.

        Returns:
            (pwm_override_pct_or_None, status_event_dict_or_None)
        """
        # TODO: Implement non-blocking step timer, progress events, and done/err summary.
        _ = (rpm, now_ms)
        return None, None

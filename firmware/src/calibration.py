"""TACH-based one-click fan auto-calibration state machine (10 steps, non-blocking)."""


def _ticks_diff(a, b):
    try:
        import time

        if hasattr(time, "ticks_diff"):
            return time.ticks_diff(a, b)
    except ImportError:
        pass
    return a - b


class FanCalibrator:
    """Probes 0% PWM stop capability, minimum reliable PWM, and RPM curve via TACH."""

    STEPS = (0, 10, 20, 30, 40, 50, 60, 70, 80, 100)
    DWELL_MS = 1800

    def __init__(self, store):
        self.store = store
        self.is_running = False
        self._step_idx = 0
        self._step_start_ms = 0
        self._zero_rpm = 0
        self._curve = []

    def start(self, now_ms):
        """Begin non-blocking calibration sweep."""
        self.is_running = True
        self._step_idx = 0
        self._step_start_ms = now_ms
        self._zero_rpm = 0
        self._curve = []
        return {
            "t": "cal",
            "st": "run",
            "step": 1,
            "tot": len(self.STEPS),
            "pwm": self.STEPS[0],
            "rpm": 0,
        }

    def cancel(self):
        """Abort calibration early and restore normal mode output."""
        if not self.is_running:
            return None
        self.is_running = False
        return {
            "t": "cal",
            "st": "cancel",
            "step": self._step_idx + 1,
            "tot": len(self.STEPS),
            "pwm": 0,
            "rpm": 0,
        }

    def step(self, rpm, now_ms):
        """Advance calibration state machine.

        Returns:
            (pwm_override_pct_or_None, status_event_dict_or_None)
        """
        if not self.is_running:
            return None, None

        duty = self.STEPS[self._step_idx]
        elapsed = _ticks_diff(now_ms, self._step_start_ms)
        if elapsed < self.DWELL_MS:
            return duty, None

        rpm_val = max(0, int(rpm))
        if duty == 0:
            self._zero_rpm = rpm_val
        elif rpm_val > 0:
            self._curve.append([duty, rpm_val])

        self._step_idx += 1
        self._step_start_ms = now_ms

        if self._step_idx < len(self.STEPS):
            next_duty = self.STEPS[self._step_idx]
            return next_duty, {
                "t": "cal",
                "st": "run",
                "step": self._step_idx + 1,
                "tot": len(self.STEPS),
                "pwm": next_duty,
                "rpm": rpm_val,
            }

        # Finished sweep
        self.is_running = False
        if not self._curve:
            return None, {
                "t": "cal",
                "st": "err",
                "step": len(self.STEPS),
                "tot": len(self.STEPS),
                "pwm": 0,
                "rpm": 0,
                "msg": "未检测到风扇转速信号，请确认 12V 与 4 线风扇已接好",
            }

        min_pwm = self._curve[0][0]
        max_rpm = max(pt[1] for pt in self._curve)
        stop_cut = 1 if self._zero_rpm > 0 else 0

        fan = self.store.state["fan"]
        fan["minPwm"] = int(min_pwm)
        fan["maxPwm"] = 100
        fan["maxRpm"] = int(max_rpm)
        fan["stopCut"] = bool(stop_cut)
        fan["rpmCurve"] = list(self._curve)
        self.store.mark_dirty(now_ms)

        return None, {
            "t": "cal",
            "st": "done",
            "step": len(self.STEPS),
            "tot": len(self.STEPS),
            "pwm": 100,
            "rpm": max_rpm,
            "minPwm": min_pwm,
            "maxRpm": max_rpm,
            "stopCut": stop_cut,
        }

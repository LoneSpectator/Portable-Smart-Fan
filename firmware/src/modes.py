"""Wind generation engine outputting normalized logical wind speed (0..100%)."""

import math

from config import (
    GEAR_COEFFS,
    MODE_CONSTANT,
    MODE_CUSTOM,
    MODE_NATURAL,
    MODE_OSCILLATION,
)


def _ticks_diff(a, b):
    try:
        import time

        if hasattr(time, "ticks_diff"):
            return time.ticks_diff(a, b)
    except ImportError:
        pass
    return a - b


def natural_envelope(t_sec):
    """Organic non-repeating breeze envelope in [0.18, 1.00] from 4 incommensurate waves."""
    w1 = math.sin(2.0 * math.pi * t_sec / 19.7)
    w2 = math.sin(2.0 * math.pi * t_sec / 11.3 + 1.1)
    w3 = math.sin(2.0 * math.pi * t_sec / 6.1 + 2.4)
    w4 = math.sin(2.0 * math.pi * t_sec / 3.7 + 0.7)
    mixed = 0.42 * w1 + 0.28 * w2 + 0.18 * w3 + 0.12 * w4  # roughly [-1, 1]
    norm = 0.5 + 0.5 * mixed
    if norm < 0.0:
        norm = 0.0
    elif norm > 1.0:
        norm = 1.0
    return 0.18 + 0.82 * norm


def evaluate_curve(curve, t_sec):
    """Linearly interpolate a custom curve slot dict at elapsed time t_sec -> [0..100]."""
    if not curve:
        return 0.0
    pts = curve.get("pts")
    per = max(1.0, float(curve.get("per", 16)))
    if not pts or len(pts) < 2:
        return 0.0
    phase = ((t_sec % per) / per) * 100.0
    if phase <= pts[0][0]:
        return max(0.0, min(100.0, float(pts[0][1])))
    if phase >= pts[-1][0]:
        return max(0.0, min(100.0, float(pts[-1][1])))
    for i in range(len(pts) - 1):
        x0, y0 = float(pts[i][0]), float(pts[i][1])
        x1, y1 = float(pts[i + 1][0]), float(pts[i + 1][1])
        if x0 <= phase <= x1:
            span = x1 - x0
            if span <= 1e-6:
                return max(0.0, min(100.0, y1))
            ratio = (phase - x0) / span
            return max(0.0, min(100.0, y0 + (y1 - y0) * ratio))
    return max(0.0, min(100.0, float(pts[-1][1])))


class WindEngine:
    """Computes normalized logical wind speed (0..100%) for all 4 modes.

    Modes 0..2 share 4 gear coefficients {0.25, 0.50, 0.75, 1.00} plus optional stepless
    speed override (1..100%). Mode 3 has 4 independent nullable curve slots with no gear
    scaling coefficient.
    """

    def __init__(self, store):
        self.store = store
        self._phase_start_ms = 0

    def filled_curve_slots(self):
        """Return list of 1-indexed custom curve slot numbers that contain a curve."""
        curves = self.store.state.get("curves", [None, None, None, None])
        return [i + 1 for i in range(4) if i < len(curves) and curves[i] is not None]

    def slot_mask(self):
        """Return 4-bit mask of non-empty custom curve slots (bit 0 = slot 1)."""
        mask = 0
        for slot_num in self.filled_curve_slots():
            mask |= 1 << (slot_num - 1)
        return mask

    def reset_phase(self, now_ms):
        self._phase_start_ms = now_ms

    def set_power(self, on, now_ms):
        on = bool(on)
        changed = bool(self.store.state["on"]) != on
        self.store.state["on"] = on
        if on:
            self._phase_start_ms = now_ms
        if changed:
            self.store.mark_dirty(now_ms)
        return on

    def toggle_power(self, now_ms):
        return self.set_power(not self.store.state["on"], now_ms)

    def set_mode_and_gear(self, mode, gear=None, now_ms=0):
        """Set mode (0..3) and optional 1-indexed gear/slot (1..4)."""
        st = self.store.state
        m = max(MODE_CONSTANT, min(MODE_CUSTOM, int(mode)))
        st["m"] = m
        if gear is not None:
            g = max(1, min(4, int(gear)))
            st["gears"][m] = g
            if m < MODE_CUSTOM:
                st["stepless"][m] = False
                st["speeds"][m] = int(round(GEAR_COEFFS[g - 1] * 100))
        self._phase_start_ms = now_ms
        self.store.mark_dirty(now_ms)
        return m, st["gears"][m]

    def set_stepless_speed(self, mode, percent, now_ms):
        """Set stepless percent (1..100) for modes 0..2."""
        st = self.store.state
        m = max(MODE_CONSTANT, min(MODE_NATURAL, int(mode)))
        v = max(1, min(100, int(round(float(percent)))))
        st["m"] = m
        st["stepless"][m] = True
        st["speeds"][m] = v
        self.store.mark_dirty(now_ms)
        return v

    def next_mode(self, now_ms):
        """Cycle 0 -> 1 -> 2 (-> 3 if any curve slot filled) -> 0."""
        st = self.store.state
        filled = self.filled_curve_slots()
        cur = st["m"]
        if filled:
            nxt = (cur + 1) % 4
            if nxt == MODE_CUSTOM and st["gears"][MODE_CUSTOM] not in filled:
                st["gears"][MODE_CUSTOM] = filled[0]
        else:
            nxt = (cur + 1) % 3
        st["m"] = nxt
        self._phase_start_ms = now_ms
        self.store.mark_dirty(now_ms)
        return nxt

    def next_gear(self, now_ms):
        """Step gear 1..4 for modes 0..2, or cycle non-empty slots in mode 3."""
        st = self.store.state
        m = st["m"]
        if m < MODE_CUSTOM:
            g = (st["gears"][m] % 4) + 1
            st["gears"][m] = g
            st["stepless"][m] = False
            st["speeds"][m] = int(round(GEAR_COEFFS[g - 1] * 100))
            self.store.mark_dirty(now_ms)
            return g

        filled = self.filled_curve_slots()
        if not filled:
            return st["gears"][MODE_CUSTOM]
        cur = st["gears"][MODE_CUSTOM]
        if cur in filled:
            idx = (filled.index(cur) + 1) % len(filled)
            nxt = filled[idx]
        else:
            nxt = filled[0]
        st["gears"][MODE_CUSTOM] = nxt
        self._phase_start_ms = now_ms
        self.store.mark_dirty(now_ms)
        return nxt

    def current_coeff(self):
        """Return effective coefficient k in (0..1] for modes 0..2."""
        st = self.store.state
        m = st["m"]
        if m >= MODE_CUSTOM:
            return 1.0
        if st["stepless"][m]:
            return max(0.01, min(1.0, st["speeds"][m] / 100.0))
        g = max(1, min(4, st["gears"][m]))
        return GEAR_COEFFS[g - 1]

    def current_brightness(self):
        """Return RGB LED gear/stepless brightness level in [0.05, 1.00]."""
        st = self.store.state
        m = st["m"]
        if m < MODE_CUSTOM and st["stepless"][m]:
            return max(0.05, min(1.0, st["speeds"][m] / 100.0))
        g = max(1, min(4, st["gears"][m]))
        return GEAR_COEFFS[g - 1]

    def current_saturation(self):
        """Backward-compatible alias for current_brightness()."""
        return self.current_brightness()

    def current_gear(self):
        m = self.store.state["m"]
        return max(1, min(4, int(self.store.state["gears"][m])))

    def compute_logical_speed(self, now_ms):
        """Return normalized logical speed in [0.0, 100.0] for current state and elapsed time."""
        st = self.store.state
        if not st["on"]:
            return 0.0
        m = st["m"]
        t_sec = max(0.0, _ticks_diff(now_ms, self._phase_start_ms) / 1000.0)

        if m == MODE_CONSTANT:
            return round(100.0 * self.current_coeff(), 2)
        if m == MODE_OSCILLATION:
            per = max(3.0, min(12.0, float(st.get("oscPer", 6))))
            phase = (t_sec % per) / per
            env = 0.30 + 0.70 * (0.5 - 0.5 * math.cos(2.0 * math.pi * phase))
            return round(100.0 * self.current_coeff() * env, 2)
        if m == MODE_NATURAL:
            return round(100.0 * self.current_coeff() * natural_envelope(t_sec), 2)

        # MODE_CUSTOM: direct output from selected slot, no scaling coefficient
        slot_idx = max(0, min(3, int(st["gears"][MODE_CUSTOM]) - 1))
        curves = st.get("curves", [None, None, None, None])
        curve = curves[slot_idx] if slot_idx < len(curves) else None
        return round(evaluate_curve(curve, t_sec), 2)

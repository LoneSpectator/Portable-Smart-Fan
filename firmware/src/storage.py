"""Flash configuration persistence for RP2040 LittleFS (and host testing)."""

import json
import os

from config import (
    DEFAULT_BLE_NAME,
    MAX_CURVE_POINTS,
    MAX_SCHEDULES,
    MODE_CONSTANT,
    MODE_CUSTOM,
    make_default_state,
)


def _ticks_diff(a, b):
    try:
        import time

        if hasattr(time, "ticks_diff"):
            return time.ticks_diff(a, b)
    except ImportError:
        pass
    return a - b


def _clamp_int(val, lo, hi, default):
    try:
        iv = int(round(float(val)))
    except (TypeError, ValueError):
        return default
    if iv < lo:
        return lo
    if iv > hi:
        return hi
    return iv


def sanitize_curve(curve):
    """Validate and normalize a custom curve slot dict, or return None if empty/invalid."""
    if not isinstance(curve, dict):
        return None
    pts_raw = curve.get("pts")
    if not isinstance(pts_raw, list) or len(pts_raw) < 2:
        return None
    cleaned = []
    for p in pts_raw[:MAX_CURVE_POINTS]:
        if isinstance(p, (list, tuple)) and len(p) >= 2:
            tx = _clamp_int(p[0], 0, 100, 0)
            wy = _clamp_int(p[1], 0, 100, 0)
            cleaned.append([tx, wy])
    if len(cleaned) < 2:
        return None
    cleaned.sort(key=lambda pair: pair[0])
    return {
        "per": _clamp_int(curve.get("per", 16), 5, 60, 16),
        "pts": cleaned,
    }


def sanitize_schedule(item, fallback_id=1):
    """Validate and normalize one schedule entry (t=0 once, t=1 cycle)."""
    if not isinstance(item, dict):
        return None
    sid = _clamp_int(item.get("id", fallback_id), 1, 99999, fallback_id)
    en = 1 if item.get("en", 1) else 0
    days = _clamp_int(item.get("days", 0), 0, 127, 0)
    typ = _clamp_int(item.get("t", 0), 0, 1, 0)
    if typ == 0:
        hm = item.get("hm")
        if not isinstance(hm, (list, tuple)) or len(hm) < 2:
            return None
        return {
            "id": sid,
            "en": en,
            "t": 0,
            "act": 1 if item.get("act", 1) else 0,
            "hm": [_clamp_int(hm[0], 0, 23, 8), _clamp_int(hm[1], 0, 59, 0)],
            "days": days,
        }
    st = item.get("st")
    ed = item.get("ed")
    if (
        not isinstance(st, (list, tuple))
        or len(st) < 2
        or not isinstance(ed, (list, tuple))
        or len(ed) < 2
    ):
        return None
    on_s = _clamp_int(item.get("onS", 300), 0, 85500, 300)
    off_s = _clamp_int(item.get("offS", 600), 0, 85500, 600)
    if on_s == 0 and off_s == 0:
        on_s = 60
    return {
        "id": sid,
        "en": en,
        "t": 1,
        "onS": on_s,
        "offS": off_s,
        "st": [_clamp_int(st[0], 0, 23, 9), _clamp_int(st[1], 0, 59, 0)],
        "ed": [_clamp_int(ed[0], 0, 23, 18), _clamp_int(ed[1], 0, 59, 0)],
        "days": days,
    }


def sanitize_ble_name(name):
    """Sanitize BLE broadcast name (1..18 safe printable chars)."""
    if not isinstance(name, str):
        return DEFAULT_BLE_NAME
    filtered = "".join(ch for ch in name.strip() if 32 <= ord(ch) <= 126)
    filtered = filtered.replace("\r", "").replace("\n", "")
    if not filtered:
        return DEFAULT_BLE_NAME
    return filtered[:18]


def _merge_state(raw):
    base = make_default_state()
    if not isinstance(raw, dict):
        return base

    base["on"] = bool(raw.get("on", False))
    base["m"] = _clamp_int(raw.get("m", MODE_CONSTANT), MODE_CONSTANT, MODE_CUSTOM, MODE_CONSTANT)

    gears = raw.get("gears")
    if isinstance(gears, list) and len(gears) >= 4:
        base["gears"] = [_clamp_int(gears[i], 1, 4, base["gears"][i]) for i in range(4)]

    stepless = raw.get("stepless")
    if isinstance(stepless, list) and len(stepless) >= 3:
        base["stepless"] = [bool(stepless[i]) for i in range(3)]

    speeds = raw.get("speeds")
    if isinstance(speeds, list) and len(speeds) >= 3:
        base["speeds"] = [_clamp_int(speeds[i], 1, 100, base["speeds"][i]) for i in range(3)]

    base["oscPer"] = _clamp_int(raw.get("oscPer", 6), 3, 12, 6)
    base["ledMode"] = "sleep" if raw.get("ledMode") == "sleep" else "always"
    base["standbyBle"] = bool(raw.get("standbyBle", True))

    curves = raw.get("curves")
    if isinstance(curves, list):
        out_curves = []
        for i in range(4):
            item = curves[i] if i < len(curves) else None
            out_curves.append(sanitize_curve(item))
        base["curves"] = out_curves

    scheds = raw.get("scheds")
    if isinstance(scheds, list):
        out_scheds = []
        for idx, item in enumerate(scheds[:MAX_SCHEDULES]):
            norm = sanitize_schedule(item, fallback_id=idx + 1)
            if norm is not None:
                out_scheds.append(norm)
        base["scheds"] = out_scheds

    fan_raw = raw.get("fan")
    if isinstance(fan_raw, dict):
        fan = base["fan"]
        fan["minPwm"] = _clamp_int(fan_raw.get("minPwm", fan["minPwm"]), 1, 90, fan["minPwm"])
        fan["maxPwm"] = _clamp_int(fan_raw.get("maxPwm", fan["maxPwm"]), fan["minPwm"], 100, fan["maxPwm"])
        if "stopCut" in fan_raw:
            fan["stopCut"] = bool(fan_raw.get("stopCut"))
        elif fan_raw.get("zeroStop") == "mosfet":
            fan["stopCut"] = True
        fan["kickPct"] = _clamp_int(fan_raw.get("kickPct", fan["kickPct"]), 0, 100, fan["kickPct"])
        fan["kickMs"] = _clamp_int(fan_raw.get("kickMs", fan["kickMs"]), 0, 2000, fan["kickMs"])
        fan["ppr"] = _clamp_int(fan_raw.get("ppr", fan["ppr"]), 1, 8, fan["ppr"])
        fan["freq"] = _clamp_int(fan_raw.get("freq", fan["freq"]), 1000, 50000, fan["freq"])
        fan["pwmInvert"] = bool(fan_raw.get("pwmInvert", False))
        fan["maxRpm"] = _clamp_int(fan_raw.get("maxRpm", fan["maxRpm"]), 100, 20000, fan["maxRpm"])
        curve = fan_raw.get("rpmCurve")
        if isinstance(curve, list):
            fan["rpmCurve"] = [
                [_clamp_int(p[0], 0, 100, 0), _clamp_int(p[1], 0, 25000, 0)]
                for p in curve[:20]
                if isinstance(p, (list, tuple)) and len(p) >= 2
            ]

    base["name"] = sanitize_ble_name(raw.get("name", DEFAULT_BLE_NAME))
    return base


class ConfigStore:
    """Loads and saves device settings with debounced atomic writes to limit Flash wear."""

    def __init__(self, filepath="fan_state.json", save_delay_ms=1500):
        self.filepath = filepath
        self.save_delay_ms = save_delay_ms
        self.state = make_default_state()
        self._dirty = False
        self._dirty_since_ms = 0

    def load(self):
        """Load persisted JSON settings from Flash, falling back cleanly to defaults."""
        try:
            with open(self.filepath, "r") as f:
                raw = json.load(f)
            self.state = _merge_state(raw)
        except Exception:
            self.state = make_default_state()
        self._dirty = False
        return self.state

    def mark_dirty(self, now_ms):
        """Schedule a delayed Flash write."""
        self._dirty = True
        self._dirty_since_ms = now_ms

    def save_now(self):
        """Persist current configuration atomically via temp file + rename."""
        tmp_path = self.filepath + ".tmp"
        payload = json.dumps(self.state)
        with open(tmp_path, "w") as f:
            f.write(payload)
            if hasattr(f, "flush"):
                f.flush()
        os.rename(tmp_path, self.filepath)
        self._dirty = False
        return True

    def tick(self, now_ms):
        """Persist configuration atomically when debounce window expires."""
        if not self._dirty:
            return False
        if _ticks_diff(now_ms, self._dirty_since_ms) >= self.save_delay_ms:
            try:
                return self.save_now()
            except Exception:
                self._dirty = False
                return False
        return False

    def reset_factory(self):
        """Restore factory defaults and persist immediately."""
        self.state = make_default_state()
        try:
            self.save_now()
        except Exception:
            self._dirty = False
        return self.state

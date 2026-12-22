"""WS2812B RGB status indicator (onboard GP16, mode hue x gear saturation, sleep fade)."""

from config import (
    LED_CONNECTED_FLASH_MS,
    LED_SLEEP_FADE_MS,
    LED_SLEEP_HOLD_MS,
    MODE_HUES_DEG,
    PIN_RGB_ONBOARD,
)


def _ticks_diff(a, b):
    try:
        import time

        if hasattr(time, "ticks_diff"):
            return time.ticks_diff(a, b)
    except ImportError:
        pass
    return a - b


def _gamma(val_01):
    if val_01 <= 0.0:
        return 0.0
    if val_01 >= 1.0:
        return 1.0
    return val_01 ** 2.2


def hsv_to_rgb_gamma(hue_deg, sat_01, val_01=0.22):
    """Convert HSV (hue 0..360, sat 0..1, val 0..1) into gamma-corrected 8-bit RGB tuple."""
    h = float(hue_deg) % 360.0
    s = max(0.0, min(1.0, float(sat_01)))
    v = max(0.0, min(1.0, float(val_01)))
    if v <= 0.0:
        return (0, 0, 0)

    c = v * s
    x = c * (1.0 - abs(((h / 60.0) % 2.0) - 1.0))
    m = v - c
    if h < 60.0:
        r1, g1, b1 = c, x, 0.0
    elif h < 120.0:
        r1, g1, b1 = x, c, 0.0
    elif h < 180.0:
        r1, g1, b1 = 0.0, c, x
    elif h < 240.0:
        r1, g1, b1 = 0.0, x, c
    elif h < 300.0:
        r1, g1, b1 = x, 0.0, c
    else:
        r1, g1, b1 = c, 0.0, x

    return (
        int(round(_gamma(r1 + m) * 255.0)),
        int(round(_gamma(g1 + m) * 255.0)),
        int(round(_gamma(b1 + m) * 255.0)),
    )


class RgbIndicator:
    """Drives the onboard GP16 WS2812B LED with activity-aware sleep fade & overlays."""

    BASE_VAL = 0.48  # Bright & clear through diffuser without glare

    def __init__(self):
        self.pin_onboard = PIN_RGB_ONBOARD
        self._np = None
        self._last_rgb = None
        self._last_activity_ms = 0
        self._connected_flash_until = None

    def init_hardware(self):
        from machine import Pin
        import neopixel

        self._np = neopixel.NeoPixel(Pin(self.pin_onboard, Pin.OUT), 1)
        self.off()

    def _write(self, rgb):
        if rgb == self._last_rgb:
            return rgb
        self._last_rgb = rgb
        if self._np is not None:
            self._np[0] = rgb
            self._np.write()
        return rgb

    def off(self):
        return self._write((0, 0, 0))

    def notify_activity(self, now_ms):
        """Reset sleep-mode 10s hold timer on user interaction."""
        self._last_activity_ms = now_ms

    def notify_ble_connected(self, now_ms):
        """Show 0.8s solid green confirmation when pairing succeeds."""
        self._connected_flash_until = now_ms + LED_CONNECTED_FLASH_MS

    def compute_color(self, state, saturation_01, pairing_active, stalled, now_ms):
        """Compute desired (r, g, b) tuple without writing hardware (easy to unit test)."""
        # Overlay 1: BLE pairing connection confirmation (solid green for 800 ms)
        if self._connected_flash_until is not None:
            if _ticks_diff(self._connected_flash_until, now_ms) > 0:
                return (0, 140, 30)
            self._connected_flash_until = None

        # Overlay 2: BLE pairing active -> medium-speed 360° rainbow flow (2.4s/cycle)
        if pairing_active:
            hue = (now_ms * 360 // 2400) % 360
            return hsv_to_rgb_gamma(hue, 1.0, 0.45)

        # Standby / OFF: strictly dark
        if not state.get("on", False):
            return (0, 0, 0)

        # Overlay 3: Fan stall alert -> 4 Hz red-orange warning blink
        if stalled:
            if ((now_ms // 125) % 2) == 0:
                return (180, 24, 0)
            return (0, 0, 0)

        # Normal indicator: Mode Hue x Gear/Stepless Saturation
        mode_idx = max(0, min(3, int(state.get("m", 0))))
        hue = MODE_HUES_DEG[mode_idx]
        sat = max(0.15, min(1.0, float(saturation_01)))
        val = self.BASE_VAL

        if state.get("ledMode") == "sleep":
            elapsed = _ticks_diff(now_ms, self._last_activity_ms)
            if elapsed >= LED_SLEEP_HOLD_MS + LED_SLEEP_FADE_MS:
                return (0, 0, 0)
            if elapsed >= LED_SLEEP_HOLD_MS:
                fade = 1.0 - float(elapsed - LED_SLEEP_HOLD_MS) / float(LED_SLEEP_FADE_MS)
                val *= max(0.0, min(1.0, fade))

        return hsv_to_rgb_gamma(hue, sat, val)

    def update(self, state, saturation_01, pairing_active, stalled, now_ms):
        rgb = self.compute_color(state, saturation_01, pairing_active, stalled, now_ms)
        return self._write(rgb)

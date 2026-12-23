"""WS2812B RGB status indicator (onboard GP16, pure die channels x gear brightness, sleep fade)."""

import math

from config import (
    LED_BREATH_PERIOD_MS,
    LED_CONNECTED_FLASH_MS,
    LED_FAST_BLINK_HALF_MS,
    LED_SLEEP_FADE_MS,
    LED_SLEEP_HOLD_MS,
    MODE_RGB_WEIGHTS,
    NEOPIXEL_RGB_ORDER,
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


def scale_mode_rgb(mode_idx, brightness_01, fade_01=1.0):
    """Scale pure LED die channels by perceptual gear brightness (1..4 gears -> 16/44/93/160)."""
    idx = max(0, min(3, int(mode_idx)))
    wr, wg, wb = MODE_RGB_WEIGHTS[idx]
    lvl = max(0.05, min(1.0, float(brightness_01)))
    fade = max(0.0, min(1.0, float(fade_01)))
    if fade <= 0.0:
        return (0, 0, 0)
    peak = (6.0 * fade) + 154.0 * ((lvl * fade) ** 2.0)
    return (
        max(0, min(255, int(round(wr * peak)))),
        max(0, min(255, int(round(wg * peak)))),
        max(0, min(255, int(round(wb * peak)))),
    )


def compute_red_breath_rgb(now_ms):
    """Smooth 2.4s pure-red raised-cosine Gamma-2.0 breathing ((6,0,0) <-> (160,0,0))."""
    phase = ((int(now_ms) % LED_BREATH_PERIOD_MS) / float(LED_BREATH_PERIOD_MS)) * (2.0 * math.pi)
    wave = 0.5 - 0.5 * math.cos(phase)
    red = max(0, min(255, int(round(6.0 + 154.0 * (wave ** 2.0)))))
    return (red, 0, 0)


class RgbIndicator:
    """Drives the onboard GP16 WS2812B LED with pure mode channels, brightness gears & overlays."""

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
        self._np.ORDER = NEOPIXEL_RGB_ORDER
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

    def compute_color(self, state, brightness_01, pairing_active, stalled, now_ms, calibrating=False):
        """Compute desired (r, g, b) tuple without writing hardware (easy to unit test)."""
        # Overlay 1: BLE pairing connection confirmation (solid pure green for 800 ms)
        if self._connected_flash_until is not None:
            if _ticks_diff(self._connected_flash_until, now_ms) > 0:
                return (0, 160, 0)
            self._connected_flash_until = None

        # Overlay 2: BLE pairing active -> 4 Hz pure blue fast blink
        if pairing_active:
            if ((now_ms // LED_FAST_BLINK_HALF_MS) % 2) == 0:
                return (0, 0, 160)
            return (0, 0, 0)

        # Overlay 3: Fan auto-calibration -> smooth 2.4s pure red breathing
        if calibrating:
            return compute_red_breath_rgb(now_ms)

        # Standby / OFF: strictly dark
        if not state.get("on", False):
            return (0, 0, 0)

        # Overlay 4: Fan stall alert -> 4 Hz pure red fast blink
        if stalled:
            if ((now_ms // LED_FAST_BLINK_HALF_MS) % 2) == 0:
                return (160, 0, 0)
            return (0, 0, 0)

        # Normal indicator: pure mode die channels x perceptual gear/stepless brightness
        fade = 1.0
        if state.get("ledMode") == "sleep":
            elapsed = _ticks_diff(now_ms, self._last_activity_ms)
            if elapsed >= LED_SLEEP_HOLD_MS + LED_SLEEP_FADE_MS:
                return (0, 0, 0)
            if elapsed >= LED_SLEEP_HOLD_MS:
                fade = max(0.0, min(1.0, 1.0 - float(elapsed - LED_SLEEP_HOLD_MS) / float(LED_SLEEP_FADE_MS)))

        return scale_mode_rgb(state.get("m", 0), brightness_01, fade)

    def update(self, state, brightness_01, pairing_active, stalled, now_ms, calibrating=False):
        rgb = self.compute_color(
            state, brightness_01, pairing_active, stalled, now_ms, calibrating=calibrating
        )
        return self._write(rgb)

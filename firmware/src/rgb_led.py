"""WS2812B RGB status indicator skeleton (onboard GP16 + single external high-brightness GP6)."""

from config import PIN_RGB_EXT, PIN_RGB_ONBOARD


class RgbIndicator:
    """Drives status LEDs for mode colors, brightness, pairing blink, gear flash, and stall alert."""

    def __init__(self):
        self.pin_onboard = PIN_RGB_ONBOARD
        self.pin_ext = PIN_RGB_EXT

    def trigger_gear_blinks(self, gear_num, color_hex, now_ms):
        """Queue N short blinks to visually indicate selected gear."""
        # TODO: Implement transient non-blocking blink queue.
        _ = (gear_num, color_hex, now_ms)

    def update(self, state, output_pct, pairing_active, ble_connected, stalled, now_ms):
        """Push current RGB frame to PIO WS2812B state machines."""
        # TODO: Implement gamma scaling, breathe/wind effects, pairing blink, and stall warning overlay.
        _ = (state, output_pct, pairing_active, ble_connected, stalled, now_ms)

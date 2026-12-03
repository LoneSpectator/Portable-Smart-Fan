"""Dual tactile button controller skeleton (debounce, 3s power, 2.5s chord BLE pair)."""

from config import (
    BTN_CHORD_WINDOW_MS,
    BTN_DEBOUNCE_MS,
    BTN_PAIR_LONG_MS,
    BTN_POWER_LONG_MS,
)

EVT_POWER_TOGGLE = "power_toggle"
EVT_NEXT_MODE = "next_mode"
EVT_NEXT_GEAR = "next_gear"
EVT_BLE_PAIR = "ble_pair"


class DualButtonController:
    """Tracks two active-low buttons and emits conflict-free button events."""

    def __init__(
        self,
        debounce_ms=BTN_DEBOUNCE_MS,
        power_long_ms=BTN_POWER_LONG_MS,
        pair_long_ms=BTN_PAIR_LONG_MS,
        chord_window_ms=BTN_CHORD_WINDOW_MS,
    ):
        self.debounce_ms = debounce_ms
        self.power_long_ms = power_long_ms
        self.pair_long_ms = pair_long_ms
        self.chord_window_ms = chord_window_ms

    def update(self, pwr_pressed, gear_pressed, now_ms):
        """Process raw button states at now_ms and return list of EVT_* events."""
        # TODO: Implement debouncing, 300ms chord detection, 3s power hold, and release guard.
        _ = (pwr_pressed, gear_pressed, now_ms)
        return []

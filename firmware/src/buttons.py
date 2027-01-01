"""Dual tactile button controller (debounce, 3s power hold, 2.5s chord BLE pair)."""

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


def _ticks_diff(a, b):
    try:
        import time

        if hasattr(time, "ticks_diff"):
            return time.ticks_diff(a, b)
    except ImportError:
        pass
    return a - b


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

        # Debounce tracking
        self._raw_pwr = False
        self._raw_gear = False
        self._pwr_change_ms = 0
        self._gear_change_ms = 0
        self._pwr = False
        self._gear = False

        # Press timing & guards
        self._pwr_down_ms = None
        self._gear_down_ms = None
        self._chord_start_ms = None
        self._chord_armed = False
        self._pwr_long_fired = False
        self._suppress_until_all_up = False

    def _debounce(self, pwr_raw, gear_raw, now_ms):
        if pwr_raw != self._raw_pwr:
            self._raw_pwr = pwr_raw
            self._pwr_change_ms = now_ms
        elif pwr_raw != self._pwr and _ticks_diff(now_ms, self._pwr_change_ms) >= self.debounce_ms:
            self._pwr = pwr_raw

        if gear_raw != self._raw_gear:
            self._raw_gear = gear_raw
            self._gear_change_ms = now_ms
        elif gear_raw != self._gear and _ticks_diff(now_ms, self._gear_change_ms) >= self.debounce_ms:
            self._gear = gear_raw

    def update(self, pwr_pressed, gear_pressed, now_ms):
        """Process raw boolean button states at now_ms and return list of EVT_* events."""
        events = []
        prev_pwr = self._pwr
        prev_gear = self._gear
        self._debounce(bool(pwr_pressed), bool(gear_pressed), now_ms)
        pwr = self._pwr
        gear = self._gear

        if pwr and not prev_pwr:
            self._pwr_down_ms = now_ms
            self._pwr_long_fired = False
        if gear and not prev_gear:
            self._gear_down_ms = now_ms

        # Both released: clear chord suppression guard
        if not pwr and not gear:
            if not self._suppress_until_all_up:
                if prev_pwr and not prev_gear and not self._pwr_long_fired:
                    events.append(EVT_NEXT_MODE)
                elif prev_gear and not prev_pwr:
                    events.append(EVT_NEXT_GEAR)
            self._pwr_down_ms = None
            self._gear_down_ms = None
            self._chord_start_ms = None
            self._chord_armed = False
            self._pwr_long_fired = False
            self._suppress_until_all_up = False
            return events

        # Detect simultaneous dual-button press within chord window
        if pwr and gear:
            if (
                not self._suppress_until_all_up
                and self._pwr_down_ms is not None
                and self._gear_down_ms is not None
                and abs(_ticks_diff(self._pwr_down_ms, self._gear_down_ms)) <= self.chord_window_ms
            ):
                self._chord_armed = True
                self._suppress_until_all_up = True
            if not self._chord_armed:
                return events
            # A release observed for just one poll may never become a
            # debounced release. It still interrupts the continuous hold.
            if not (self._raw_pwr and self._raw_gear):
                self._chord_start_ms = None
            elif self._chord_start_ms is None:
                if (min(_ticks_diff(now_ms, self._pwr_change_ms),
                        _ticks_diff(now_ms, self._gear_change_ms)) >= self.debounce_ms):
                    self._chord_start_ms = now_ms
            elif _ticks_diff(now_ms, self._chord_start_ms) >= self.pair_long_ms:
                self._chord_start_ms = None
                self._chord_armed = False
                events.append(EVT_BLE_PAIR)
            return events

        # A debounced partial release breaks the hold. Re-arm only after both lift.
        if self._suppress_until_all_up:
            self._chord_start_ms = None
            self._chord_armed = False
            return events

        if pwr and not gear:
            if prev_gear:
                # Gear button released while pwr still held: avoid stray mode toggle
                self._gear_down_ms = None
            if (
                self._pwr_down_ms is not None
                and not self._pwr_long_fired
                and _ticks_diff(now_ms, self._pwr_down_ms) >= self.power_long_ms
            ):
                self._pwr_long_fired = True
                events.append(EVT_POWER_TOGGLE)
        elif gear and not pwr:
            if prev_pwr and not self._pwr_long_fired:
                events.append(EVT_NEXT_MODE)
                self._pwr_down_ms = None

        return events

"""Wind generation engine skeleton outputting normalized logical wind speed (0..100%)."""

from config import MODE_CONSTANT, MODE_MAX_GEARS


class WindEngine:
    """Computes normalized logical wind speed (0..100%) for all 4 standalone modes.

    Downstream hardware mapping (deadband avoidance & zero-stop strategy) is handled
    by FanDriver according to the active FanProfile so modes stay fan-agnostic.
    """

    def __init__(self, store):
        self.store = store

    def toggle_power(self, now_ms):
        """Toggle fan power ON/OFF."""
        # TODO: Update state power flag and mark store dirty.
        _ = now_ms
        return True

    def next_mode(self, now_ms):
        """Cycle between Constant, Oscillation, Scene, and Custom Curve modes."""
        # TODO: Increment mode index modulo 4 and reset phase clock.
        _ = now_ms
        return MODE_CONSTANT

    def next_gear(self, now_ms):
        """Advance mode-specific gear with wrap-around."""
        # TODO: Step 1-indexed gear bounded by MODE_MAX_GEARS[active_mode].
        _ = (now_ms, MODE_MAX_GEARS)
        return 1

    def compute_logical_speed(self, now_ms):
        """Return normalized logical speed in [0.0, 100.0] for current mode and elapsed time."""
        # TODO: Dispatch to Constant / Oscillation / Natural Scene / Custom Curve evaluators.
        _ = now_ms
        return 0.0

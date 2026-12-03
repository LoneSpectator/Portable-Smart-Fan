"""Flash configuration persistence skeleton for RP2040 LittleFS."""

from config import make_default_state


class ConfigStore:
    """Loads and saves device settings with debounced writes to limit Flash wear."""

    def __init__(self, filepath="fan_state.json", save_delay_ms=1500):
        self.filepath = filepath
        self.save_delay_ms = save_delay_ms
        self.state = make_default_state()

    def load(self):
        """Load persisted JSON settings from Flash, falling back to defaults."""
        # TODO: Read and validate JSON from self.filepath.
        return self.state

    def mark_dirty(self, now_ms):
        """Schedule a delayed Flash write."""
        # TODO: Record timestamp for debounced save.
        _ = now_ms

    def tick(self, now_ms):
        """Persist configuration atomically when debounce window expires."""
        # TODO: Write temp file and atomically rename to self.filepath.
        _ = now_ms
        return False

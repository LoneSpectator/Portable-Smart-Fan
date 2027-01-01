"""Host-side RTC and schedule tests using a byte-addressed DS323x stand-in."""

import errno
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from ble_uart import BleUartService  # noqa: E402
from modes import WindEngine  # noqa: E402
from rtc_clock import RtcClock, decode_ds323x_regs, encode_ds323x_time  # noqa: E402
from scheduler import TimerScheduler  # noqa: E402
from storage import ConfigStore  # noqa: E402

NOW = (2026, 12, 22, 1, 8, 30, 0)
LEAP_DAY = (2028, 2, 29, 1, 23, 59, 59)


class FakePin:
    IN = 0
    PULL_UP = 1

    def __init__(self, *args):
        pass


class FakeBus:
    def __init__(self):
        self.regs = bytearray(0x13)
        self.regs[:7] = encode_ds323x_time(NOW)
        self.present = True
        self.probe_error = None
        self.probes = []
        self.fail_read = self.fail_write = self.ignore_write = None
        self.writes = []

    def scan(self):
        # MicroPython's scan skips an address on any transfer error.
        return [0x68] if self.present and self.probe_error is None else []

    def writeto(self, addr, data):
        self.probes.append((addr, data))
        if self.probe_error is not None:
            raise OSError(self.probe_error)
        if not self.present or addr != 0x68:
            raise OSError(errno.ENODEV)
        return 0

    def readfrom_mem(self, addr, reg, size):
        if not self.present or reg == self.fail_read:
            raise OSError(errno.EIO)
        return bytes(self.regs[reg:reg + size])

    def writeto_mem(self, addr, reg, data):
        if not self.present or reg == self.fail_write:
            raise OSError(errno.EIO)
        self.writes.append((reg, data))
        if reg != self.ignore_write:
            self.regs[reg:reg + len(data)] = data


class FakeInternal:
    def __init__(self):
        self.dt = NOW + (0,)
        self.ignore_write = False

    def datetime(self, dt=None):
        if dt is None:
            return self.dt
        if not self.ignore_write:
            self.dt = dt


class TestRtcClock(unittest.TestCase):
    def setUp(self):
        self.bus = FakeBus()
        self.internal = FakeInternal()
        machine = SimpleNamespace(
            I2C=lambda *args, **kwargs: self.bus, Pin=FakePin, RTC=lambda: self.internal,
        )
        modules = patch.dict(sys.modules, machine=machine)
        modules.start()
        self.addCleanup(modules.stop)
        self.clock = RtcClock()

    def assert_untrusted(self):
        self.assertFalse(self.clock.synced)
        self.assertIsNone(self.clock.get_datetime())

    def test_osf_survives_probe_alarm_clear_and_reboot_until_sync(self):
        self.bus.regs[0x0F] = 0x8B
        self.assertTrue(self.clock.detect())
        self.assert_untrusted()
        self.assertEqual(self.bus.regs[0x0F], 0x8B)
        self.clock.clear_alarm()
        self.assertEqual(self.bus.regs[0x0F], 0x88)
        self.clock = RtcClock()
        self.assertTrue(self.clock.detect())
        self.assert_untrusted()
        self.assertTrue(self.clock.set_datetime(list(LEAP_DAY)))
        self.assertEqual(self.bus.regs[0x0F], 0x08)
        self.assertEqual(self.internal.dt[:7], LEAP_DAY)
        self.assertEqual(self.clock.get_datetime(), LEAP_DAY)
        self.clock = RtcClock()
        self.assertTrue(self.clock.detect())
        self.assertTrue(self.clock.synced)
        self.assertEqual(self.clock.get_datetime(), LEAP_DAY)

    def test_osf_during_operation_disarms_cached_time(self):
        self.clock.detect()
        self.assertEqual(self.clock.get_datetime(0), NOW)
        self.bus.regs[0x0F] = 0x80
        self.assertIsNone(self.clock.get_datetime(1000))
        self.assert_untrusted()
        self.assertEqual(self.bus.regs[0x0F], 0x80)
        self.assertTrue(self.clock.set_datetime(NOW))
        self.bus.regs[0x0F] = 0x81
        self.clock.clear_alarm()
        self.assert_untrusted()

    def test_invalid_phone_dates_leave_good_clock_untouched(self):
        self.clock.detect()
        self.bus.writes.clear()
        for dt in (
            None, "broken", NOW[:-1], NOW + (0,), (2026, 12, 22, True, 8, 30, 0),
            (2026, 12, 22, 1, 8, "30", 0), (2026, 12, 22, 1, 8, 30, 0.5),
            (2024, 12, 22, 6, 8, 30, 0), (2100, 1, 1, 4, 0, 0, 0),
            (2026, 0, 1, 3, 0, 0, 0), (2026, 2, 29, 6, 0, 0, 0),
            (2026, 4, 31, 4, 0, 0, 0), (2026, 12, 22, 0, 8, 30, 0),
            (2026, 12, 22, 1, 24, 0, 0), (2026, 12, 22, 1, 0, -1, 0),
            (2026, 12, 22, 1, 8, 30, 60),
        ):
            with self.subTest(dt=dt):
                self.assertFalse(self.clock.set_datetime(dt))
                self.assertEqual(self.clock.get_datetime(), NOW)
        self.assertEqual(self.bus.writes, [])

    def test_bad_registers_fail_on_boot_and_during_operation(self):
        for reg, value in (
            (0, 0x1A), (1, 0x60), (2, 0x24), (2, 0x40), (2, 0x73),
            (3, 0), (3, 6), (4, 0x32), (5, 0x92), (6, 0x24),
        ):
            with self.subTest(reg=reg, value=value):
                self.bus.regs[:7] = encode_ds323x_time(NOW)
                self.clock.detect()
                self.assertTrue(self.clock.synced)
                self.bus.regs[reg] = value
                self.assertIsNone(self.clock.get_datetime())
                self.assert_untrusted()
                self.assertTrue(self.clock.detect())
                self.assert_untrusted()
        self.bus.regs[:7] = bytes([0, 0, 0, 7, 0x29, 2, 0x26])  # 2026-02-29
        self.assertTrue(self.clock.detect())
        self.assert_untrusted()

    def test_12h_clock_and_signed_temperature(self):
        for raw_hour, expected in ((0x52, 0), (0x72, 12), (0x61, 13)):
            self.bus.regs[2] = raw_hour
            decoded = decode_ds323x_regs(self.bus.regs[:7], 0x80, b"\xfc\x80")
            self.assertEqual(decoded["datetime"][4], expected)
            self.assertTrue(decoded["osf"])
            self.assertEqual(decoded["temp_c"], -3.5)

    def test_read_error_cannot_fall_back_to_internal_or_cached_time(self):
        for reg in (0x00, 0x0F):
            with self.subTest(reg=reg):
                self.bus = FakeBus()
                self.clock.detect()
                self.assertEqual(self.clock.get_datetime(0), NOW)
                self.bus.fail_read = reg
                self.assertIsNone(self.clock.get_datetime(1000))
                self.assertTrue(self.clock.detect())
                self.assertTrue(self.clock.has_external_rtc)
                self.assertFalse(self.clock.set_datetime(LEAP_DAY))
                self.assert_untrusted()

    def test_sync_rejects_raised_and_silent_external_write_failures(self):
        for fault in ("fail_write", "ignore_write"):
            for reg in (0x0E, 0x00, 0x0F):
                with self.subTest(fault=fault, reg=reg):
                    self.bus = FakeBus()
                    self.clock.detect()
                    self.assertTrue(self.clock.synced)
                    self.bus.regs[0x0E] = self.bus.regs[0x0F] = 0x80
                    setattr(self.bus, fault, reg)
                    self.assertFalse(self.clock.set_datetime(LEAP_DAY))
                    self.assert_untrusted()
                    self.assertEqual(self.bus.regs[0x0F], 0x80)

    def test_internal_readback_failure_preserves_osf(self):
        self.bus.regs[0x0F] = 0x80
        self.clock.detect()
        self.internal.ignore_write = True
        self.assertFalse(self.clock.set_datetime(LEAP_DAY))
        self.assertEqual(self.bus.regs[0x0F], 0x80)
        self.assert_untrusted()

    def send_phone_time(self):
        store = ConfigStore()
        ble = BleUartService(store, WindEngine(store), TimerScheduler(store), rtc=self.clock)
        ble._out_log = []
        ble.handle_command({"cmd": "time", "dt": list(LEAP_DAY)}, 100)
        frame = ble._out_log[-1]
        return frame["timeOk"], frame["rtcSync"]

    def test_missed_boot_probe_recovered_by_phone_sync(self):
        self.bus.regs[0x0F] = 0x80
        self.bus.present = False
        self.assertFalse(self.clock.detect())
        self.bus.present = True
        self.assertEqual(self.send_phone_time(), (1, 1))
        self.assertEqual(self.bus.probes, [(0x68, b""), (0x68, b"")])
        self.assertTrue(self.clock.has_external_rtc)
        self.assertIn((0, encode_ds323x_time(LEAP_DAY)), self.bus.writes)
        self.assertEqual(self.bus.regs[:7], encode_ds323x_time(LEAP_DAY))
        self.assertEqual(self.bus.regs[0x0F] & 0x80, 0)

    def test_late_rtc_with_failed_write_must_not_report_internal_success(self):
        self.bus.regs[0x0F] = 0x80
        self.bus.present = False
        self.clock.detect()
        self.bus.present = True
        self.bus.fail_write = 0x00
        self.assertEqual(self.send_phone_time(), (0, 0))
        self.assertTrue(self.clock.has_external_rtc)
        self.assertEqual(self.bus.regs[0x0F], 0x80)
        self.assertEqual(self.internal.dt[:7], NOW)

    def test_probe_fault_is_distinct_from_an_absent_device(self):
        for error in (errno.ETIMEDOUT, errno.EIO):
            for startup_fault in (False, True):
                with self.subTest(error=error, startup_fault=startup_fault):
                    self.clock = RtcClock()
                    self.bus = FakeBus()
                    self.bus.present = False
                    self.bus.probe_error = error if startup_fault else None
                    self.assertFalse(self.clock.detect())
                    self.bus.probe_error = error
                    self.assertEqual(self.send_phone_time(), (0, 0))
                    self.assert_untrusted()
                    self.bus.probe_error = None
                    self.bus.present = True
                    self.assertTrue(self.clock.set_datetime(LEAP_DAY))
                    self.assertTrue(self.clock.has_external_rtc)

    def test_known_device_nack_cannot_silently_downgrade_even_on_redetection(self):
        self.assertTrue(self.clock.detect())
        self.assertTrue(self.clock.synced)
        self.bus.present = False
        self.assertEqual(self.send_phone_time(), (0, 0))
        self.clock.detect()
        self.assertTrue(self.clock.has_external_rtc)
        self.assertEqual(self.send_phone_time(), (0, 0))
        self.assertEqual(self.internal.dt[:7], NOW)
        self.bus.present = True
        self.assertEqual(self.send_phone_time(), (1, 1))

    def test_internal_fallback_is_rechecked_on_each_phone_sync(self):
        self.bus.present = False
        self.clock.detect()
        self.assertEqual(self.send_phone_time(), (1, 1))
        self.assertFalse(self.clock.has_external_rtc)
        self.assertEqual(self.bus.writes, [])
        self.bus.probe_error = errno.ETIMEDOUT
        self.assertEqual(self.send_phone_time(), (0, 0))
        self.bus.probe_error = None
        self.bus.present = True
        self.assertEqual(self.send_phone_time(), (1, 1))
        self.assertIn((0, encode_ds323x_time(LEAP_DAY)), self.bus.writes)

    def test_internal_only_requires_verified_sync(self):
        self.bus.present = False
        self.assertFalse(self.clock.detect())
        self.assert_untrusted()
        self.internal.ignore_write = True
        self.assertFalse(self.clock.set_datetime(LEAP_DAY))
        self.assert_untrusted()
        self.internal.ignore_write = False
        self.assertTrue(self.clock.set_datetime(LEAP_DAY))
        self.assertEqual(self.clock.get_datetime(), LEAP_DAY)
        self.internal.dt = (2000, 1, 1, 5, 0, 0, 0, 0)
        self.assertIsNone(self.clock.get_datetime())
        self.assert_untrusted()
        self.assertEqual(self.bus.writes, [])


class TestUnsyncedScheduler(unittest.TestCase):
    def setUp(self):
        self.once = {"id": 1, "en": 1, "t": 0, "hm": [8, 30], "days": 0, "act": 1}
        self.cycle = {
            "id": 2, "en": 1, "t": 1, "st": [8, 30], "ed": [9, 0],
            "days": 0, "onS": 10, "offS": 10,
        }
        self.store = SimpleNamespace(state={"scheds": [self.once, self.cycle]})
        self.scheduler = TimerScheduler(self.store)

    def test_only_countdown_ticks_and_appears_in_telemetry(self):
        self.scheduler.start_countdown(60, True)
        self.assertEqual(self.scheduler.tick_second(40, None, True), (None, False))
        self.assertEqual(self.scheduler.compute_nearest_action(None, True), [20, 0])
        self.assertEqual(self.scheduler.tick_second(20, None, True), (False, False))
        self.assertIsNone(self.scheduler.compute_nearest_action(None, False))
        self.assertEqual(self.scheduler.tick_second(1, None, False), (None, False))
        self.assertEqual(self.once["en"], 1)
        self.assertEqual(self.cycle["en"], 1)

    def test_resync_uses_current_cycle_without_stale_exit(self):
        self.store.state["scheds"] = [self.cycle]
        self.assertEqual(self.scheduler.tick_second(1, NOW, False), (True, False))
        self.assertEqual(self.scheduler.tick_second(1, None, True), (None, False))
        later = (2026, 12, 22, 1, 9, 30, 0)
        self.assertEqual(self.scheduler.tick_second(1, later, True), (None, False))
        self.assertEqual(self.cycle["en"], 1)
        self.assertEqual(self.scheduler.tick_second(1, NOW, False), (True, False))

    def test_resync_does_not_repeat_same_weekly_minute(self):
        self.store.state["scheds"] = [self.once]
        self.once["days"] = 2
        self.assertEqual(self.scheduler.tick_second(1, NOW, False), (True, False))
        self.assertEqual(self.scheduler.tick_second(1, None, False), (None, False))
        self.assertEqual(self.scheduler.tick_second(1, NOW, False), (None, False))


if __name__ == "__main__":
    unittest.main()

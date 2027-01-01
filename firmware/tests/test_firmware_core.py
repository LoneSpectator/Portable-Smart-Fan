"""Host-side unit tests for SmartFan MicroPython core modules."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import buttons  # noqa: E402
import calibration  # noqa: E402
import config  # noqa: E402
import fan_driver  # noqa: E402
import modes  # noqa: E402
import rgb_led  # noqa: E402
import scheduler  # noqa: E402
import storage  # noqa: E402
from ble_uart import BleUartService  # noqa: E402


class TestButtons(unittest.TestCase):
    def test_short_press_mode_and_gear(self):
        ctrl = buttons.DualButtonController()
        self.assertEqual(ctrl.update(True, False, 0), [])
        self.assertEqual(ctrl.update(True, False, 40), [])
        self.assertEqual(ctrl.update(False, False, 150), [])
        self.assertEqual(ctrl.update(False, False, 200), [buttons.EVT_NEXT_MODE])

        self.assertEqual(ctrl.update(False, True, 300), [])
        self.assertEqual(ctrl.update(False, True, 340), [])
        self.assertEqual(ctrl.update(False, False, 400), [])
        self.assertEqual(ctrl.update(False, False, 450), [buttons.EVT_NEXT_GEAR])

    def test_long_press_power_fires_immediately_with_release_guard(self):
        ctrl = buttons.DualButtonController()
        ctrl.update(True, False, 0)
        ctrl.update(True, False, 40)
        self.assertEqual(ctrl.update(True, False, 2900), [])
        self.assertEqual(ctrl.update(True, False, 3040), [buttons.EVT_POWER_TOGGLE])
        # Release must NOT trigger EVT_NEXT_MODE
        ctrl.update(False, False, 3200)
        self.assertEqual(ctrl.update(False, False, 3250), [])

    def test_chord_pairing_suppresses_single_events(self):
        ctrl = buttons.DualButtonController()
        ctrl.update(True, False, 0)
        ctrl.update(True, True, 40)
        ctrl.update(True, True, 100)
        self.assertEqual(ctrl.update(True, True, 2000), [])
        self.assertEqual(ctrl.update(True, True, 2650), [buttons.EVT_BLE_PAIR])
        ctrl.update(True, False, 2700)
        self.assertEqual(ctrl.update(False, False, 2750), [])
        self.assertEqual(ctrl.update(False, False, 2850), [])


class TestWindEngine(unittest.TestCase):
    def test_default_state_and_skip_empty_custom_mode(self):
        st = storage.ConfigStore()
        eng = modes.WindEngine(st)
        self.assertFalse(st.state["on"])
        self.assertEqual(st.state["m"], config.MODE_CONSTANT)
        self.assertEqual(st.state["gears"], [1, 1, 1, 1])
        self.assertEqual(st.state["speeds"], [25, 25, 25])
        self.assertEqual(config.NEOPIXEL_RGB_ORDER, (0, 1, 2, 3))
        self.assertEqual(st.state["name"], "SmartFan")
        self.assertEqual(st.state["curves"], [None, None, None, None])

        with tempfile.TemporaryDirectory() as td:
            fst = storage.ConfigStore(filepath=str(Path(td) / "state.json"))
            fst.state["m"] = config.MODE_NATURAL
            self.assertEqual(fst.reset_factory()["m"], config.MODE_CONSTANT)

        eng.set_power(True, 0)
        self.assertEqual(eng.current_gear(), 1)
        self.assertEqual(eng.compute_logical_speed(0), 25.0)
        self.assertEqual(eng.next_mode(100), 1)
        self.assertEqual(eng.next_mode(200), 2)
        # Mode 3 has all empty slots -> must skip back to 0
        self.assertEqual(eng.next_mode(300), 0)

        # Fill slot 2 and slot 4 -> mode 3 becomes active and cycles only filled slots
        st.state["curves"][1] = {"per": 10, "pts": [[0, 20], [100, 80]]}
        st.state["curves"][3] = {"per": 10, "pts": [[0, 60], [100, 60]]}
        st.state["m"] = 2
        self.assertEqual(eng.next_mode(400), 3)
        self.assertEqual(eng.current_gear(), 2)
        self.assertEqual(eng.next_gear(500), 4)
        self.assertEqual(eng.next_gear(600), 2)

    def test_four_gears_and_stepless(self):
        st = storage.ConfigStore()
        eng = modes.WindEngine(st)
        eng.set_power(True, 0)
        for gear, expected in ((1, 25.0), (2, 50.0), (3, 75.0), (4, 100.0)):
            eng.set_mode_and_gear(0, gear, 0)
            self.assertEqual(eng.compute_logical_speed(0), expected)
            self.assertAlmostEqual(eng.current_brightness(), gear * 0.25)

        eng.set_stepless_speed(0, 63, 0)
        self.assertEqual(eng.compute_logical_speed(0), 63.0)
        self.assertAlmostEqual(eng.current_brightness(), 0.63)
        eng.set_stepless_speed(0, 1, 0)
        self.assertAlmostEqual(eng.current_brightness(), 0.05)
        eng.next_gear(10)
        self.assertFalse(st.state["stepless"][0])

    def test_oscillation_natural_and_custom_curve(self):
        st = storage.ConfigStore()
        eng = modes.WindEngine(st)
        eng.set_power(True, 0)
        eng.set_mode_and_gear(1, 4, 0)
        self.assertAlmostEqual(eng.compute_logical_speed(0), 30.0, delta=0.5)
        self.assertAlmostEqual(eng.compute_logical_speed(3000), 100.0, delta=0.5)

        eng.set_mode_and_gear(2, 2, 0)
        val = eng.compute_logical_speed(1500)
        self.assertTrue(0.0 <= val <= 50.0)

        st.state["curves"][0] = {"per": 10, "pts": [[0, 0], [50, 100], [100, 0]]}
        eng.set_mode_and_gear(3, 1, 0)
        self.assertAlmostEqual(eng.compute_logical_speed(2500), 50.0, delta=0.5)


class TestScheduler(unittest.TestCase):
    def test_countdown_and_nearest(self):
        st = storage.ConfigStore()
        sch = scheduler.TimerScheduler(st)
        sch.start_countdown(120, current_on=True)
        self.assertEqual(sch.countdown_pair(), [120, 0])
        act, _ = sch.tick_second(60, (2026, 12, 22, 1, 12, 0, 0), True)
        self.assertIsNone(act)
        self.assertEqual(sch.compute_nearest_action((2026, 12, 22, 1, 12, 0, 0), True), [60, 0])
        act, _ = sch.tick_second(60, (2026, 12, 22, 1, 12, 1, 0), True)
        self.assertIs(act, False)

    def test_once_schedule_auto_disables(self):
        st = storage.ConfigStore()
        st.state["scheds"] = [{"id": 1, "en": 1, "t": 0, "act": 1, "hm": [8, 30], "days": 0}]
        sch = scheduler.TimerScheduler(st)
        act, dirty = sch.tick_second(1, (2026, 12, 22, 1, 8, 30, 0), False)
        self.assertIs(act, True)
        self.assertTrue(dirty)
        self.assertEqual(st.state["scheds"][0]["en"], 0)

    def test_cycle_schedule_cross_midnight(self):
        st = storage.ConfigStore()
        st.state["scheds"] = [
            {
                "id": 2,
                "en": 1,
                "t": 1,
                "onS": 60,
                "offS": 60,
                "st": [23, 0],
                "ed": [7, 0],
                "days": 127,
            }
        ]
        sch = scheduler.TimerScheduler(st)
        # Enter window at 23:00:00 -> ON
        act, _ = sch.tick_second(1, (2026, 12, 22, 1, 23, 0, 0), False)
        self.assertIs(act, True)
        # At 23:01:00 -> OFF phase
        act, _ = sch.tick_second(1, (2026, 12, 22, 1, 23, 1, 0), True)
        self.assertIs(act, False)
        # Inside cross-midnight at 02:00:00 -> ON phase
        act, _ = sch.tick_second(1, (2026, 12, 23, 2, 2, 0, 0), False)
        self.assertIs(act, True)
        # Exit window at 07:00:00 -> OFF
        act, _ = sch.tick_second(1, (2026, 12, 23, 2, 7, 0, 0), True)
        self.assertIs(act, False)


class TestFanDriverRgbAndBle(unittest.TestCase):
    def test_map_logical_and_stop_cut(self):
        prof = dict(config.FAN_PRESETS["noctua_a12x25_g2"])
        self.assertEqual(fan_driver.map_logical_to_pwm(0, prof), 0.0)
        self.assertEqual(fan_driver.map_logical_to_pwm(1, prof), 20.0)
        self.assertEqual(fan_driver.map_logical_to_pwm(100, prof), 100.0)

        drv = fan_driver.FanDriver()
        drv.set_logical_speed(0, prof, 0)
        self.assertTrue(drv.power_enabled)  # stopCut=False -> 0% PWM, 12V stays ON
        prof["stopCut"] = True
        drv.set_logical_speed(0, prof, 100)
        self.assertFalse(drv.power_enabled)  # stopCut=True -> 12V MOSFET cut

    def test_rgb_sleep_fade_and_overlays(self):
        led = rgb_led.RgbIndicator()
        st = config.make_default_state()
        self.assertEqual(led.compute_color(st, 0.5, False, False, 0), (0, 0, 0))

        # BLE pairing: 4 Hz pure blue fast blink (works while OFF and ON)
        self.assertEqual(led.compute_color(st, 0.5, True, False, 0), (0, 0, 160))
        self.assertEqual(led.compute_color(st, 0.5, True, False, 130), (0, 0, 0))

        st["on"] = True
        self.assertEqual(led.compute_color(st, 0.5, True, False, 0), (0, 0, 160))
        self.assertEqual(led.compute_color(st, 0.5, True, False, 130), (0, 0, 0))

        # Fan auto-calibration: 2.4s smooth pure red breathing (works while OFF and ON)
        for pwr_flag in (False, True):
            st["on"] = pwr_flag
            self.assertEqual(led.compute_color(st, 0.5, False, False, 0, calibrating=True), (6, 0, 0))
            mid_up = led.compute_color(st, 0.5, False, False, 600, calibrating=True)
            self.assertEqual(mid_up[1:], (0, 0))
            self.assertAlmostEqual(mid_up[0], 44, delta=1)
            self.assertEqual(led.compute_color(st, 0.5, False, False, 1200, calibrating=True), (160, 0, 0))
            mid_dn = led.compute_color(st, 0.5, False, False, 1800, calibrating=True)
            self.assertEqual(mid_dn[1:], (0, 0))
            self.assertAlmostEqual(mid_dn[0], 44, delta=1)
        # BLE pairing takes precedence over calibration breathing
        self.assertEqual(led.compute_color(st, 0.5, True, False, 0, calibrating=True), (0, 0, 160))

        # Fan stall alert: 4 Hz pure red fast blink
        self.assertEqual(led.compute_color(st, 0.5, False, True, 0), (160, 0, 0))
        self.assertEqual(led.compute_color(st, 0.5, False, True, 130), (0, 0, 0))

        # Pure orthogonal channels & perceptual gear brightness (16 -> 44 -> 93 -> 160)
        expected_peaks = (16, 44, 93, 160)
        for mode_idx in (0, 1, 2, 3):
            st["m"] = mode_idx
            st["ledMode"] = "always"
            prev_sum = 0
            for gear_idx, lvl in enumerate((0.25, 0.50, 0.75, 1.00)):
                r, g, b = led.compute_color(st, lvl, False, False, 0)
                pk = expected_peaks[gear_idx]
                if mode_idx == 0:
                    self.assertEqual((r, g, b), (0, 0, pk))
                elif mode_idx == 1:
                    self.assertEqual((r, g, b), (pk, pk, 0))
                elif mode_idx == 2:
                    self.assertEqual((r, g, b), (0, pk, 0))
                else:
                    self.assertEqual((r, g, b), (pk, 0, pk))
                cur_sum = r + g + b
                self.assertGreater(cur_sum, prev_sum)
                prev_sum = cur_sum

        # Sleep fade: 10s hold -> 0.5s linear fade keeping pure channel -> OFF
        st["m"] = 0
        st["ledMode"] = "sleep"
        led.notify_activity(1000)
        lit = led.compute_color(st, 1.0, False, False, 5000)
        fading = led.compute_color(st, 1.0, False, False, 11250)
        dark = led.compute_color(st, 1.0, False, False, 11600)
        self.assertEqual(lit, (0, 0, 160))
        self.assertEqual(fading[0], 0)
        self.assertEqual(fading[1], 0)
        self.assertGreater(lit[2], fading[2])
        self.assertGreater(fading[2], 0)
        self.assertEqual(dark, (0, 0, 0))

    def test_ble_er7_guard_and_commands(self):
        with tempfile.TemporaryDirectory() as td:
            st = storage.ConfigStore(filepath=str(Path(td) / "state.json"))
            eng = modes.WindEngine(st)
            sch = scheduler.TimerScheduler(st)
            cal = calibration.FanCalibrator(st)
            ble = BleUartService(st, eng, sch, cal)
            ble._out_log = []
            ble._last_connected = True
            ble.is_connected = lambda: True

            # Before sync, notify_ready is False
            self.assertFalse(ble.notify_ready)
            ble.feed_bytes(b"OK\r\nER+7\r\n", 100)
            self.assertFalse(ble.notify_ready)

            # A UART read may end mid-command or contain several complete lines.
            ble.feed_bytes(b'OK\r\n{"cmd":"sy', 180)
            self.assertFalse(ble.notify_ready)
            ble.feed_bytes(b'nc"}\n{"cmd":"fa', 200)
            self.assertTrue(ble.notify_ready)
            types = [f["t"] for f in ble._out_log]
            self.assertEqual(types, ["state", "curve", "curve", "curve", "curve", "scheds"])
            ble.feed_bytes(b'n","stopCut":1}\n', 220)
            self.assertTrue(st.state["fan"]["stopCut"])

            # Write curve slot 1
            ble.feed_bytes(
                json.dumps({"cmd": "curve", "slot": 1, "data": {"per": 12, "pts": [[0, 20], [100, 80]]}}).encode()
                + b"\n",
                300,
            )
            self.assertEqual(st.state["curves"][0]["per"], 12)

            # ER+7 drops notify_ready back to False
            ble.feed_bytes(b"ER+7\r\n", 400)
            self.assertFalse(ble.notify_ready)


if __name__ == "__main__":
    unittest.main()

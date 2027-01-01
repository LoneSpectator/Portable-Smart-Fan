"""Host regressions for paired buttons and simultaneous calibration/control events."""

import json
import operator
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import buttons  # noqa: E402
import config  # noqa: E402
from ble_uart import BleUartService  # noqa: E402
from fan_driver import FanDriver  # noqa: E402
from modes import WindEngine  # noqa: E402
from scheduler import TimerScheduler  # noqa: E402
from storage import ConfigStore  # noqa: E402


class TestChord(unittest.TestCase):
    def test_one_sample_release_restarts_continuous_hold(self):
        for step, release in ((50, 2500), (20, 2520)):
            for partial in ((True, False), (False, True)):
                with self.subTest(step=step, partial=partial):
                    ctrl = buttons.DualButtonController()
                    events = []
                    for t in range(0, 6000, step):
                        pair = partial if t == release else (True, True)
                        events.extend((t, e) for e in ctrl.update(*pair, t))
                    self.assertEqual(len(events), 1)
                    self.assertEqual(events[0][1], buttons.EVT_BLE_PAIR)
                    self.assertGreaterEqual(events[0][0], release + step + 2500)

    def test_partial_release_breaks_hold_until_both_buttons_lift(self):
        for partial in ((True, False), (False, True)):
            with self.subTest(partial=partial):
                ctrl = buttons.DualButtonController()
                both = (True, True)
                up = (False, False)
                for now, pressed in (
                    (0, both), (40, both),
                    (1100, partial), (1140, partial),
                    (2500, both), (2540, both), (5100, both),
                    (5200, partial), (5240, partial),
                    (5300, up), (5340, up),
                    (5400, both), (5440, both), (7939, both),
                ):
                    self.assertEqual(ctrl.update(*pressed, now), [], now)
                self.assertEqual(ctrl.update(*both, 7940), [buttons.EVT_BLE_PAIR])
                self.assertEqual(ctrl.update(*both, 11000), [])

    def test_release_pending_debounce_at_threshold(self):
        ctrl = buttons.DualButtonController()
        ctrl.update(True, True, 0)
        ctrl.update(True, True, 40)
        self.assertEqual(ctrl.update(False, True, 2520), [])
        self.assertEqual(ctrl.update(False, True, 2540), [])
        self.assertEqual(ctrl.update(False, True, 2560), [])


class TestTimerEdges(unittest.TestCase):
    def test_skipped_rtc_second_does_not_miss_a_phase(self):
        store = ConfigStore()
        store.state["scheds"] = [
            dict(id=1, en=1, t=1, st=[8, 30], ed=[9, 0], onS=60, offS=60, days=127)
        ]
        timer = TimerScheduler(store)

        def observe(ms, minute, second, on):
            return timer.poll(ms, (2027, 1, 1, 4, 8, minute, second), on)[0]

        self.assertIs(observe(0, 30, 59, False), True)
        self.assertIs(observe(1008, 31, 1, True), False)
        self.assertIsNone(observe(2016, 31, 2, True))  # manual override
        self.assertIs(observe(2037, 32, 7, False), True)  # phone time adjustment
        self.assertIs(observe(2058, 31, 57, True), False)
        self.assertIsNone(observe(2079, 31, 57, True))

    def test_countdown_uses_command_time_and_survives_rollover(self):
        store = ConfigStore()
        timer = TimerScheduler(store)
        ble = BleUartService(store, WindEngine(store), timer)
        ble.handle_command({"cmd": "cd", "sec": 1}, 980)
        for ms in (1000, 1979):
            self.assertIsNone(timer.poll(ms, None, False)[0])
            self.assertEqual(timer.countdown_pair(), [1, 1])
        self.assertIs(timer.poll(1980, None, False)[0], True)
        self.assertIsNone(timer.poll(1981, None, False)[0])
        wrap = SimpleNamespace(
            ticks_diff=lambda a, b: (a - b + 4096) % 8192 - 4096,
            ticks_add=lambda a, b: (a + b) % 8192,
        )
        with patch("scheduler.time", wrap):
            timer.start_countdown(3, True, 8100)
            self.assertIsNone(timer.poll(998, None, True)[0])
            self.assertEqual(timer.countdown_pair(), [2, 0])
            self.assertIsNone(timer.poll(2907, None, True)[0])
            self.assertIs(timer.poll(2908, None, True)[0], False)


class TestClockCommands(unittest.TestCase):
    def test_failed_sync_lost_reply_is_corrected_by_every_telemetry_frame(self):
        store = ConfigStore()
        rtc = Mock(synced=True)
        ble = BleUartService(store, WindEngine(store), TimerScheduler(store), rtc=rtc)
        ble._last_connected = True
        ble._out_log = []
        ble.handle_command({"cmd": "sync"}, 0)
        rtc.synced = False
        rtc.set_datetime.return_value = False
        ble.handle_command({"cmd": "time", "seq": 65535}, 125)
        self.assertEqual(ble._out_log[-1]["seq"], 65535)
        self.assertEqual(ble._out_log[-1]["timeOk"], 0)
        ble._out_log.clear()  # reply lost
        for ms in (500, 1000):
            ble.poll(0, 0, False, (2027, 1, 1, 4, 8, 30, 0), ms)
            frame = ble._out_log[-1]
            self.assertEqual(frame["t"], "tele")
            self.assertEqual(frame["rtcSync"], 0)
            self.assertIsNone(frame["nxt"])
            self.assertNotIn("seq", frame)
        for seq in (0, -1, 65536, "1", True, None):
            ble.handle_command({"cmd": "time", "seq": seq}, 1100)
            self.assertNotIn("seq", ble._out_log[-1])

    def test_clock_loss_notifies_once_and_hides_stale_schedule(self):
        store = ConfigStore()
        store.state["scheds"] = [dict(id=1, en=1, t=0, act=1, hm=[8, 30], days=0)]
        rtc = Mock(synced=True)
        stale = (2027, 1, 1, 4, 8, 29, 59)
        ble = BleUartService(store, WindEngine(store), TimerScheduler(store), rtc=rtc)
        ble._last_connected = True
        ble.handle_command({"cmd": "sync"}, 0)
        ble._out_log = []
        rtc.synced = False
        ble.poll(0, 0, False, stale, 500)
        ble.poll(0, 0, False, stale, 1000)
        self.assertEqual([f["t"] for f in ble._out_log], ["state", "tele", "tele"])
        self.assertEqual(ble._out_log[0]["rtcSync"], 0)
        self.assertNotIn("timeOk", ble._out_log[0])
        self.assertIsNone(ble._out_log[1]["nxt"])

    def test_time_reports_write_result_separately_from_existing_trust(self):
        store = ConfigStore()
        rtc = Mock(synced=True)
        ble = BleUartService(store, WindEngine(store), TimerScheduler(store), rtc=rtc)
        ble._out_log = []
        rtc.set_datetime.return_value = False
        ble.handle_command({"cmd": "time", "dt": []}, 0)
        self.assertEqual(ble._out_log[-1]["timeOk"], 0)
        self.assertEqual(ble._out_log[-1]["rtcSync"], 1)
        rtc.set_datetime.return_value = True
        ble.handle_command({"cmd": "time", "dt": [2027, 1, 1, 4, 8, 30, 0]}, 10)
        self.assertEqual(ble._out_log[-1]["timeOk"], 1)
        self.assertNotIn("timeOk", ble.build_state_frame())
        ble.rtc = None
        ble.handle_command({"cmd": "time"}, 20)
        self.assertEqual(ble._out_log[-1]["timeOk"], 0)
        self.assertEqual(ble._out_log[-1]["rtcSync"], 0)


class TestCalibrationShutdown(unittest.TestCase):
    def test_tach_uses_external_pull_and_ignores_power_down_edge(self):
        machine = Mock()
        fan = FanDriver()
        with patch.dict(sys.modules, machine=machine):
            fan.init_hardware()
        machine.Pin.assert_any_call(config.PIN_FAN_TACH, machine.Pin.IN, pull=None)
        pulse = machine.Pin.return_value.irq.call_args.kwargs["handler"]
        fan.set_raw_pwm(50)
        pulse(None)
        pulse(None)
        self.assertEqual(fan.read_rpm(500), 120)
        fan.power_off()
        pulse(None)
        fan.set_raw_pwm(50)
        self.assertEqual(fan.read_rpm(1000), 0)

    def test_main_loop_shutdown_during_sweep(self):
        for source in ("button", "ble", "countdown", "once", "cycle", "reset"):
            with self.subTest(source=source), tempfile.TemporaryDirectory() as tmp:
                self.run_shutdown(source, str(Path(tmp) / "state.json"))

    def run_shutdown(self, source, filename):
        # Run real command dispatch, buttons, timers, calibration and fan output.
        store = ConfigStore(filepath=filename)
        store.state["fan"]["pwmInvert"] = True
        commands = b'{"cmd":"cal","act":"start"}\n'
        at_stop = b""
        if source == "ble":
            at_stop = b'{"cmd":"pwr","on":0}\n'
        elif source == "reset":
            at_stop = b'{"cmd":"sys","reset":1}\n'
        elif source == "countdown":
            commands += b'{"cmd":"cd","sec":3}\n'
            # Deliberately stale wall time must neither fire nor advertise this item.
            store.state["scheds"] = [dict(id=1, en=1, t=0, act=1, hm=[8, 30], days=0)]
        elif source == "once":
            store.state["scheds"] = [dict(id=1, en=1, t=0, act=0, hm=[8, 30], days=0)]
        elif source == "cycle":
            store.state["scheds"] = [
                dict(id=1, en=1, t=1, st=[8, 29], ed=[9, 0], onS=60, offS=60, days=127)
            ]
        store.save_now()
        rtc = Mock(synced=source != "countdown")
        rtc.get_datetime.side_effect = lambda t: (2027, 1, 1, 4, 8, 30, 0) if t >= 3000 else (
            2027, 1, 1, 4, 8, 29, 59
        )

        pins = {n: Mock() for n in range(30)}
        for pin in pins.values():
            pin.value.return_value = 1
        if source == "button":
            pins[config.PIN_BTN_PWR_MODE].value.return_value = 0
        machine = Mock()
        machine.Pin.side_effect = lambda n, *a, **kw: pins[n]
        pwm = machine.PWM.return_value
        enable = pins[config.PIN_FAN_PWR_EN]
        uart = machine.UART.return_value
        uart.any.side_effect = [True, False, False, bool(at_stop), False]
        uart.read.side_effect = [commands, at_stop]
        frames = []

        def assert_off():
            self.assertFalse(store.state["on"])
            self.assertEqual(enable.value.call_args.args, (0,))
            self.assertEqual(pwm.duty_u16.call_args.args, (0,))

        def capture(line):
            frame = json.loads(line)
            if frame.get("st") == "cancel":
                assert_off()
            frames.append(frame)

        uart.write.side_effect = capture
        if source == "reset":
            reset = store.reset_factory

            def checked_reset():
                assert_off()
                return reset()

            store.reset_factory = checked_reset

        # Boot, start, debounce, first nonzero PWM step, OFF, one further tick.
        class EndLoop(Exception):
            pass

        clock = SimpleNamespace(
            ticks_ms=Mock(side_effect=[0, 0, 40, 1800, 3040, 3600, EndLoop]),
            ticks_diff=operator.sub, ticks_add=operator.add, sleep_ms=lambda ms: None,
        )
        with patch.dict(sys.modules, machine=machine):
            import main

            with patch.multiple(
                main, time=clock, ConfigStore=lambda: store, RtcClock=lambda: rtc, RgbIndicator=Mock()
            ), self.assertRaises(EndLoop):
                main.main()
        assert_off()
        self.assertIn(call(1), enable.value.call_args_list)
        self.assertIn(call(int(0.9 * 65535)), pwm.duty_u16.call_args_list)
        self.assertEqual([f["st"] for f in frames if f["t"] == "cal"], ["run", "run", "cancel"])
        telemetry = [f for f in frames if f["t"] == "tele"]
        for f in telemetry[-2:]:
            self.assertEqual([f["on"], f["out"], f["rpm"], f["stall"]], [0, 0, 0, 0])
        if source == "countdown":
            self.assertEqual(telemetry[0]["nxt"], [2, 0])
            self.assertIsNone(telemetry[-1]["nxt"])
            self.assertTrue(store.state["scheds"][0]["en"])
        elif source == "once":
            self.assertFalse(store.state["scheds"][0]["en"])
        elif source == "reset":
            self.assertEqual(store.state, config.make_default_state())


if __name__ == "__main__":
    unittest.main()

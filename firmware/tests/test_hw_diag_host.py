"""Host-side tests for standalone hardware diagnostics."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import hw_diag  # noqa: E402


class TestHwDiagHelpers(unittest.TestCase):
    def test_bcd_to_int(self):
        self.assertEqual(hw_diag.bcd_to_int(0x00), 0)
        self.assertEqual(hw_diag.bcd_to_int(0x59), 59)
        self.assertEqual(hw_diag.bcd_to_int(0x26), 26)

    def test_int_to_bcd_and_roundtrip(self):
        self.assertEqual(hw_diag.int_to_bcd(0), 0x00)
        self.assertEqual(hw_diag.int_to_bcd(22), 0x22)
        self.assertEqual(hw_diag.int_to_bcd(59), 0x59)
        dt = (2026, 12, 22, 1, 12, 45, 9)  # Tuesday (0=Mon..6=Sun)
        raw = hw_diag.encode_ds323x_time(dt)
        self.assertEqual(len(raw), 7)
        got = hw_diag.decode_ds323x_regs(raw, 0x00, bytes([25, 0x00]))
        self.assertEqual(got["datetime"], dt)
        self.assertFalse(got["osf"])

    def test_needs_time_sync(self):
        host = (2026, 12, 22, 1, 12, 45, 10)
        self.assertTrue(hw_diag._needs_time_sync((2000, 1, 1, 5, 0, 0, 0), host))
        self.assertTrue(hw_diag._needs_time_sync((2000, 1, 1, 5, 0, 0, 0), None))
        self.assertFalse(hw_diag._needs_time_sync((2026, 12, 22, 1, 12, 45, 8), host))
        self.assertTrue(hw_diag._needs_time_sync((2026, 12, 22, 1, 12, 45, 7), host))
        self.assertTrue(hw_diag._needs_time_sync((2026, 12, 21, 0, 12, 45, 10), host))
        self.assertFalse(hw_diag._needs_time_sync((2026, 12, 22, 1, 12, 45, 10), None))

    def test_decode_ds323x_regs_positive_and_osf(self):
        # 2026-12-22 (Tue, reg=2 -> wday_0_mon=1) 14:35:09, OSF=1, temp=+25.25°C
        time_7b = bytes([0x09, 0x35, 0x14, 0x02, 0x22, 0x12, 0x26])
        status_b = 0x80
        temp_2b = bytes([25, 0x40])
        got = hw_diag.decode_ds323x_regs(time_7b, status_b, temp_2b)
        self.assertEqual(got["datetime"], (2026, 12, 22, 1, 14, 35, 9))
        self.assertTrue(got["osf"])
        self.assertEqual(got["temp_c"], 25.25)

    def test_decode_ds323x_regs_negative_temp(self):
        # -3.50°C in DS323x two's complement: MSB = -4 (0xFC), frac = 0x80 (+0.50) -> -3.50
        time_7b = bytes([0x00, 0x00, 0x08, 0x01, 0x01, 0x01, 0x26])
        got = hw_diag.decode_ds323x_regs(time_7b, 0x00, bytes([0xFC, 0x80]))
        self.assertFalse(got["osf"])
        self.assertEqual(got["temp_c"], -3.5)

    def test_parse_wsb01_lines_valid(self):
        sample = "TM+BLE-Waveshare\r\nOK\r\nTD+SPP-Waveshare\r\nOK\r\nTB+0E3510BC56EF\r\nOK\r\n"
        got = hw_diag.parse_wsb01_lines(sample)
        self.assertTrue(got["ack"])
        self.assertEqual(got["ble_name"], "BLE-Waveshare")
        self.assertEqual(got["spp_name"], "SPP-Waveshare")
        self.assertEqual(got["ble_mac"], "0E3510BC56EF")
        self.assertIsNone(got["ble_info"])

    def test_parse_wsb01_lines_empty_and_noise(self):
        self.assertFalse(hw_diag.parse_wsb01_lines("")["ack"])
        self.assertFalse(hw_diag.parse_wsb01_lines("garbage\r\n12345")["ack"])

    def test_classify_carrier_pullups(self):
        topo, status, _ = hw_diag.classify_carrier_pullups(
            {"GP0": True, "GP1": True, "GP5": True, "GP3": True}
        )
        self.assertEqual((topo, status), ("carrier_detected", "PASS"))

        topo, status, _ = hw_diag.classify_carrier_pullups(
            {"GP0": False, "GP1": False, "GP5": False, "GP3": False}
        )
        self.assertEqual((topo, status), ("bare_rp2040_ble", "PASS"))

        topo, status, _ = hw_diag.classify_carrier_pullups(
            {"GP0": True, "GP1": False, "GP5": True, "GP3": False}
        )
        self.assertEqual((topo, status), ("partial_pullups", "WARN"))


class TestHwDiagHardware(unittest.TestCase):
    HOST = (2028, 2, 29, 1, 8, 30, 1)
    OLD = (2026, 12, 22, 1, 12, 45, 9)

    def setUp(self):
        self.regs = bytearray(0x13)
        self.regs[:7] = hw_diag.encode_ds323x_time(self.OLD)
        self.regs[0x0E] = 0x04
        self.regs[0x0F] = 0x8B
        self.ignored = None
        self.bus = Mock()
        self.bus.scan.return_value = [0x68]
        self.bus.readfrom_mem.side_effect = self.read
        self.bus.writeto_mem.side_effect = self.write
        self.pin = Mock(IN=0, OUT=1, PULL_UP=2, PULL_DOWN=3, IRQ_FALLING=4)
        self.pin.return_value.value.return_value = 1
        self.internal = Mock()
        machine = SimpleNamespace(
            I2C=Mock(return_value=self.bus), RTC=Mock(return_value=self.internal),
            Pin=self.pin, PWM=Mock(),
        )
        modules = patch.dict(sys.modules, machine=machine)
        modules.start()
        self.addCleanup(modules.stop)

    def read(self, addr, reg, size):
        self.assertEqual(addr, 0x68)
        return bytes(self.regs[reg:reg + size])

    def write(self, addr, reg, data):
        self.assertEqual(addr, 0x68)
        if reg != self.ignored:
            self.regs[reg:reg + len(data)] = data

    def test_standalone_ram_injection_verifies_before_osf_clear(self):
        # Same single file that hw_check.py sends over the raw REPL.
        namespace = {}
        with patch.dict(sys.modules, config=None, rtc_clock=None):
            exec((SRC_DIR / "hw_diag.py").read_text(encoding="utf-8"), namespace)
            self.regs[0x0E] = 0x80
            report = namespace["check_rtc"](self.HOST)
        self.assertEqual(report["status"], "PASS")
        self.assertTrue(report["initialized"])
        self.assertFalse(report["osf"])
        self.assertEqual(self.regs[0x0E:0x10], b"\x04\x0b")
        events = self.bus.method_calls
        write_time = events.index(call.writeto_mem(0x68, 0, hw_diag.encode_ds323x_time(self.HOST)))
        clear_osf = events.index(call.writeto_mem(0x68, 0x0F, b"\x0b"))
        self.assertIn(call.readfrom_mem(0x68, 0, 7), events[write_time + 1:clear_osf])
        self.assertIn(call.readfrom_mem(0x68, 0x0F, 1), events[clear_osf + 1:])
        self.internal.datetime.assert_called_once_with(self.HOST + (0,))

    def test_osf_survives_missing_or_invalid_host_time(self):
        for host in (
            None, self.HOST[:-1], "broken", (2024, 1, 1, 0, 0, 0, 0),
            (2100, 1, 1, 4, 0, 0, 0), (2027, 2, 29, 0, 0, 0, 0),
            (2028, 2, 29, 2, 8, 30, 1), (2028, 2, 29, True, 8, 30, 1),
            (2028, 2, 29, 1, 8, 30, 60),
        ):
            with self.subTest(host=host):
                report = hw_diag.check_rtc(host)
                self.assertEqual(report["status"], "WARN")
                self.assertEqual(report["status_hex"], "0x8B")
                self.assertFalse(report["initialized"])
        self.bus.writeto_mem.assert_not_called()
        self.internal.datetime.assert_not_called()

    def test_no_rtc_init_is_read_only_even_with_a_host(self):
        for flags, expected in ((0x8B, "WARN"), (0, "PASS")):
            self.regs[0x0F] = flags
            report = hw_diag.check_rtc(self.OLD, auto_init=False)
            self.assertEqual(report["status"], expected)
            self.assertEqual(report["osf"], bool(flags & 0x80))
        self.bus.writeto_mem.assert_not_called()
        self.internal.datetime.assert_not_called()

    def test_no_host_never_replaces_invalid_registers_with_a_default(self):
        self.regs[0x0F] = 0
        for reg, value in ((0, 0x1A), (1, 0x60), (2, 0x40), (3, 0), (3, 6),
                           (4, 0x32), (5, 0x92), (6, 0x00)):
            with self.subTest(reg=reg, value=value):
                self.regs[:7] = hw_diag.encode_ds323x_time(self.OLD)
                self.regs[reg] = value
                report = hw_diag.check_rtc()
                self.assertEqual(report["status"], "WARN")
                self.assertIsNone(report["datetime"])
        self.bus.writeto_mem.assert_not_called()
        self.internal.datetime.assert_not_called()

    def test_ignored_writes_do_not_sync_internal_time(self):
        for reg in (0x0E, 0x00, 0x0F):
            with self.subTest(reg=reg):
                self.regs[0x0E] = 0x80
                self.ignored = reg
                report = hw_diag.check_rtc(self.HOST)
                self.assertEqual(report["status"], "WARN")
                self.assertTrue(report["osf"])
                self.assertEqual(self.regs[0x0F], 0x8B)
                self.assertFalse(report["initialized"])
        self.internal.datetime.assert_not_called()

    def test_incomplete_and_failed_reads_do_not_acknowledge_osf(self):
        for fail_at in (1, 2):
            reads = []

            def fail_read(addr, reg, size):
                if reg == 0x00:
                    reads.append(reg)
                    if len(reads) == fail_at:
                        if fail_at == 1:
                            return b""
                        raise OSError("NACK")
                return self.read(addr, reg, size)

            self.bus.readfrom_mem.side_effect = fail_read
            report = hw_diag.check_rtc(self.HOST)
            self.assertEqual(report["status"], "WARN")
            self.assertTrue(report["detected"])
            self.assertEqual(self.regs[0x0F], 0x8B)
        self.internal.datetime.assert_not_called()

    def test_healthy_external_clock_can_seed_internal_without_host(self):
        self.regs[0x0F] = 0x08
        report = hw_diag.check_rtc()
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["datetime"], list(self.OLD))
        self.bus.writeto_mem.assert_not_called()
        self.internal.datetime.assert_called_once_with(self.OLD + (0,))

    def test_missing_osf_readback_never_seeds_internal_clock(self):
        def after_clear(addr, reg, size):
            if reg == 0x0F and not self.regs[reg] & 0x80:
                raise OSError("NACK")
            return self.read(addr, reg, size)

        self.bus.readfrom_mem.side_effect = after_clear
        report = hw_diag.check_rtc(self.HOST)
        self.assertEqual(report["status"], "WARN")
        self.assertFalse(report["initialized"])
        self.assertIsNone(report["osf"])
        self.internal.datetime.assert_not_called()

    def test_osf_appearing_during_control_update_is_not_acknowledged(self):
        self.regs[0x0E:0x10] = b"\x80\x00"

        def stop_clock(addr, reg, data):
            self.write(addr, reg, data)
            self.regs[0x0F] = 0x80

        self.bus.writeto_mem.side_effect = stop_clock
        report = hw_diag.check_rtc(self.OLD)
        self.assertEqual(report["status"], "WARN")
        self.assertTrue(report["osf"])
        self.bus.writeto_mem.assert_called_once_with(0x68, 0x0E, b"\x04")
        self.internal.datetime.assert_not_called()

    @patch("time.sleep_ms", create=True)
    def test_gp3_has_no_internal_pull_during_pin_and_fan_checks(self, _sleep):
        report = hw_diag.check_pins()
        self.assertEqual(report["topology"], "carrier_detected")
        self.assertIsNone(report["pullup_hits"]["GP3"])
        hw_diag.check_fan(duties=(35,))
        tach_calls = [c for c in self.pin.call_args_list if c.args[0] == 3]
        self.assertEqual(tach_calls, [call(3, self.pin.IN, pull=None)] * 2)


if __name__ == "__main__":
    unittest.main()

"""Host-side unit tests for pure parsing and classification helpers in hw_diag.py."""

import sys
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()

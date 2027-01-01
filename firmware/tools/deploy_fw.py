#!/usr/bin/env python3
"""Zero-dependency deployment CLI to flash SmartFan MicroPython firmware to RP2040-BLE."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from hw_check import (  # noqa: E402
    enter_raw_repl,
    exec_raw,
    exit_raw_repl,
    find_serial_port,
    install_file,
    open_raw_serial,
)

SRC_DIR = Path(__file__).resolve().parents[1] / "src"

FW_FILES = (
    "config.py",
    "storage.py",
    "buttons.py",
    "modes.py",
    "scheduler.py",
    "fan_driver.py",
    "calibration.py",
    "rtc_clock.py",
    "rgb_led.py",
    "ble_uart.py",
    "hw_diag.py",
    "main.py",
)


def main() -> int:
    parser = argparse.ArgumentParser(description="部署 SmartFan 全量 MicroPython 固件到 RP2040-BLE")
    parser.add_argument("--port", help="指定串口路径（默认自动扫描 /dev/cu.usbmodem* 或 /dev/ttyACM*）")
    parser.add_argument("--skip-reset", action="store_true", help="上传并自检后不触发软复位启动 /main.py")
    parser.add_argument(
        "--reset-state",
        action="store_true",
        help="清除板端 /fan_state.json 历史存档，恢复出厂默认（首次开机为匀速模式）",
    )
    args = parser.parse_args()

    port = find_serial_port(args.port)
    fd = open_raw_serial(port)
    try:
        enter_raw_repl(fd)
        print(f"目标串口: {port}")
        for name in FW_FILES:
            local = SRC_DIR / name
            if not local.is_file():
                raise SystemExit(f"缺少固件文件: {local}")
            sz = install_file(fd, local, f"/{name}")
            print(f"  [OK] /{name:<16s} ({sz:5d} B)")

        if args.reset_state:
            reset_code = (
                "import os\n"
                "for p in ('/fan_state.json', '/fan_state.json.tmp'):\n"
                "    try:\n"
                "        os.remove(p)\n"
                "        print('REMOVED:' + p)\n"
                "    except OSError:\n"
                "        pass\n"
            )
            r_out = exec_raw(fd, reset_code, timeout_s=5.0)
            for ln in r_out.splitlines():
                if ln.startswith("REMOVED:"):
                    print(f"  [RESET] 已清除 {ln[len('REMOVED:'):]}")

        smoke_code = (
            "import sys, os, json\n"
            "for m in ('config','storage','buttons','modes','scheduler','fan_driver','calibration','rtc_clock','rgb_led','ble_uart','hw_diag','main'):\n"
            "    sys.modules.pop(m, None)\n"
            "import config, storage, modes, scheduler, fan_driver, calibration, rtc_clock, rgb_led, ble_uart\n"
            "st = storage.ConfigStore()\n"
            "st.load()\n"
            "st.state['on'] = False\n"
            "eng = modes.WindEngine(st)\n"
            "sch = scheduler.TimerScheduler(st)\n"
            "fan = fan_driver.FanDriver()\n"
            "fan.init_hardware(st.state['fan'])\n"
            "cal = calibration.FanCalibrator(st)\n"
            "rtc = rtc_clock.RtcClock()\n"
            "rtc_ext = rtc.detect()\n"
            "rgb = rgb_led.RgbIndicator()\n"
            "rgb.init_hardware()\n"
            # Exercise the real MicroPython parser before attaching the hardware UART.
            "probe = ble_uart.BleUartService(st, eng, sch)\n"
            "probe._out_log = []\n"
            "probe.feed_bytes(b'{\"cmd\":\"sync\"}\\n', 0)\n"
            "if [f['t'] for f in probe._out_log] != ['state', 'curve', 'curve', 'curve', 'curve', 'scheds']:\n"
            "    raise RuntimeError('BLE sync failed')\n"
            "del probe\n"
            "ble = ble_uart.BleUartService(st, eng, sch, cal, rtc, rgb)\n"
            "ble.init_hardware()\n"
            "ble_init = ble.init_module()\n"
            "stat = os.statvfs('/')\n"
            "print('SMOKE_JSON:' + json.dumps({\n"
            "    'firmware': config.FIRMWARE_VERSION,\n"
            "    'name': st.state['name'],\n"
            "    'on': st.state['on'],\n"
            "    'mode': st.state['m'],\n"
            "    'gear': st.state['gears'][0],\n"
            "    'rtc_ext': rtc_ext,\n"
            "    'rtc_sync': rtc.synced,\n"
            "    'ble_init': ble_init,\n"
            "    'fs_free_kb': (stat[0] * stat[3]) // 1024,\n"
            "}))\n"
        )
        out = exec_raw(fd, smoke_code, timeout_s=15.0)
        line = next((ln for ln in out.splitlines() if ln.startswith("SMOKE_JSON:")), None)
        if not line:
            raise RuntimeError(f"板端冒烟自检未返回预期结果:\n{out}")
        print(f"冒烟检查: {line[len('SMOKE_JSON:'):]}")

        if not args.skip_reset:
            import os

            exit_raw_repl(fd)
            os.write(fd, b"\x04")
            time.sleep(0.15)
            print("已触发软复位，主控开始运行 /main.py（默认关机待机、灯灭、BLE 广播 SmartFan）")
        return 0
    finally:
        import os

        try:
            exit_raw_repl(fd)
        except Exception:
            pass
        try:
            os.close(fd)
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())

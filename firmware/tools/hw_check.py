#!/usr/bin/env python3
"""Zero-dependency host CLI for RP2040-BLE hardware bring-up diagnostics.

Talks directly to MicroPython Raw REPL over USB CDC using only Python 3 stdlib.
No pyserial or mpremote installation required.
"""

from __future__ import annotations

import argparse
import base64
import fcntl
import glob
import json
import os
import select
import struct
import sys
import termios
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PY = REPO_ROOT / "firmware" / "src" / "config.py"
HW_DIAG_PY = REPO_ROOT / "firmware" / "src" / "hw_diag.py"

STATUS_LABELS = {
    "PASS": "PASS",
    "SKIP": "SKIP",
    "WARN": "WARN",
    "FAIL": "FAIL",
}

CHECK_TITLES = {
    "mcu": "MCU / 电源 / Flash",
    "pins": "引脚与载板拓扑",
    "rgb": "板载 RGB (GP16)",
    "ble": "蓝牙模组 WS-B01",
    "rtc": "外置 RTC (DS323x)",
    "fan": "4-Pin 风扇 / PWM",
}


def find_serial_port(explicit_port: str | None) -> str:
    if explicit_port:
        return explicit_port
    if sys.platform == "darwin":
        candidates = sorted(glob.glob("/dev/cu.usbmodem*"))
    else:
        candidates = sorted(glob.glob("/dev/ttyACM*"))
    if not candidates:
        raise SystemExit("未检测到 MicroPython 串口设备（请确认 USB 已连接且未处于 BOOTSEL 模式）")
    return candidates[0]


def open_raw_serial(port: str) -> int:
    fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        attrs = termios.tcgetattr(fd)
        attrs[0] = 0  # iflag
        attrs[1] = 0  # oflag
        attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL  # cflag
        attrs[3] = 0  # lflag
        attrs[4] = termios.B115200
        attrs[5] = termios.B115200
        termios.tcsetattr(fd, termios.TCSANOW, attrs)

        # Assert DTR | RTS so RP2040 TinyUSB CDC transmits REPL output
        tiocmbis = 0x8004746C if sys.platform == "darwin" else 0x5415
        fcntl.ioctl(fd, tiocmbis, struct.pack("I", 0x002 | 0x004))
        time.sleep(0.15)
        return fd
    except Exception:
        os.close(fd)
        raise


def _drain(fd: int, window_s: float = 0.08) -> bytes:
    out = bytearray()
    t0 = time.monotonic()
    while time.monotonic() - t0 < window_s:
        r, _, _ = select.select([fd], [], [], 0.02)
        if r:
            chunk = os.read(fd, 4096)
            if not chunk:
                break
            out.extend(chunk)
    return bytes(out)


def _read_until(fd: int, marker: bytes, timeout_s: float) -> bytes:
    buf = bytearray()
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout_s:
        remaining = max(0.02, min(0.1, timeout_s - (time.monotonic() - t0)))
        r, _, _ = select.select([fd], [], [], remaining)
        if r:
            chunk = os.read(fd, 4096)
            if chunk:
                buf.extend(chunk)
                if marker in buf:
                    return bytes(buf)
    raise TimeoutError(f"等待串口响应 {marker!r} 超时，已收到: {bytes(buf[-200:])!r}")


def enter_raw_repl(fd: int) -> None:
    os.write(fd, b"\r\x03\x03")
    time.sleep(0.12)
    _drain(fd, 0.12)
    os.write(fd, b"\r\x01")
    _read_until(fd, b"raw REPL; CTRL-B to exit\r\n>", timeout_s=3.0)


def exit_raw_repl(fd: int) -> None:
    try:
        os.write(fd, b"\x02")
        time.sleep(0.05)
    except OSError:
        pass


def exec_raw(
    fd: int,
    code: str,
    timeout_s: float = 20.0,
    stream_prefix: str | None = None,
) -> str:
    payload = code.encode("utf-8") + b"\x04"
    # Write in small chunks so USB CDC buffer stays responsive under O_NONBLOCK
    view = memoryview(payload)
    offset = 0
    write_deadline = time.monotonic() + max(5.0, timeout_s)
    while offset < len(view):
        if time.monotonic() > write_deadline:
            raise TimeoutError("向串口写入脚本超时")
        end = min(offset + 256, len(view))
        try:
            written = os.write(fd, view[offset:end])
            offset += written
            if written == 0:
                time.sleep(0.01)
        except BlockingIOError:
            select.select([], [fd], [], 0.05)

    header = _read_until(fd, b"OK", timeout_s=5.0)
    ok_idx = header.index(b"OK")
    buf = bytearray(header[ok_idx + 2 :])

    printed_pos = 0
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout_s:
        if buf.count(b"\x04") >= 2 and b">" in buf[buf.rfind(b"\x04") :]:
            break
        remaining = max(0.02, min(0.1, timeout_s - (time.monotonic() - t0)))
        r, _, _ = select.select([fd], [], [], remaining)
        if r:
            chunk = os.read(fd, 4096)
            if chunk:
                buf.extend(chunk)
                if stream_prefix:
                    first_ctrl = buf.find(b"\x04")
                    scan_end = len(buf) if first_ctrl == -1 else first_ctrl
                    while True:
                        nl = buf.find(b"\n", printed_pos, scan_end)
                        if nl == -1:
                            break
                        line = bytes(buf[printed_pos:nl]).decode("utf-8", errors="replace").strip()
                        printed_pos = nl + 1
                        if line.startswith(stream_prefix):
                            print(line, flush=True)
    else:
        raise TimeoutError(f"执行 MicroPython 脚本超时 ({timeout_s}s)")

    parts = bytes(buf).split(b"\x04")
    stdout = parts[0].decode("utf-8", errors="replace")
    stderr = parts[1].decode("utf-8", errors="replace") if len(parts) > 1 else ""
    if stderr.strip():
        raise RuntimeError(f"设备端执行报错:\n{stderr.strip()}")
    return stdout


BOOT_MAIN_PY = (
    '"""Hardware bring-up standalone button -> RGB responder (SW1=Red, SW2=Green, Both=Blue)."""\n'
    "import hw_diag\n"
    "hw_diag.watch_buttons(0)\n"
)


def install_bytes(fd: int, raw: bytes, remote_path: str) -> int:
    b64 = base64.b64encode(raw).decode("ascii")
    exec_raw(
        fd,
        f"import binascii\nf = open({remote_path!r}, 'wb')\n",
        timeout_s=5.0,
    )
    chunk_size = 240  # multiple of 4 for base64
    for i in range(0, len(b64), chunk_size):
        seg = b64[i : i + chunk_size]
        exec_raw(fd, f"f.write(binascii.a2b_base64('{seg}'))\n", timeout_s=5.0)
    out = exec_raw(
        fd,
        f"f.close()\nimport os\nprint(os.stat({remote_path!r})[6])\n",
        timeout_s=5.0,
    )
    remote_size = int(out.strip().splitlines()[-1])
    if remote_size != len(raw):
        raise RuntimeError(f"写入 {remote_path} 长度不匹配: local={len(raw)} remote={remote_size}")
    return remote_size


def install_file(fd: int, local_path: Path, remote_path: str) -> int:
    return install_bytes(fd, local_path.read_bytes(), remote_path)


def print_report(port: str, report: dict) -> None:
    print(f"串口: {port}")
    print("-" * 72)
    checks = report.get("checks", {})
    for key in ("mcu", "pins", "rgb", "ble", "rtc", "fan"):
        if key not in checks:
            continue
        item = checks[key]
        status = STATUS_LABELS.get(item.get("status", "WARN"), item.get("status", "WARN"))
        title = CHECK_TITLES.get(key, key)
        detail = item.get("detail", "")
        print(f"[{status:4s}] {title:<18s} | {detail}")
    print("-" * 72)
    overall = "PASS (无 FAIL 项)" if report.get("ok") else "FAIL (存在失败项，请检查上方输出)"
    print(f"总结: {overall}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Portable Smart Fan RP2040-BLE 硬件快速自检工具")
    parser.add_argument("--port", help="指定串口路径（默认自动扫描 /dev/cu.usbmodem* 或 /dev/ttyACM*）")
    parser.add_argument("--no-fan", action="store_true", help="跳过 25kHz PWM / TACH 扫速测试")
    parser.add_argument("--no-rgb", action="store_true", help="跳过 GP16 RGB 闪烁测试")
    parser.add_argument("--no-rtc-init", action="store_true", help="仅读取 RTC，不自动初始化寄存器或校时")
    parser.add_argument("--no-boot-loop", action="store_true", help="配合 --install 使用：不写入上电常驻按键亮灯 /main.py")
    parser.add_argument("--buttons", type=int, metavar="SEC", help="进入交互式按键监控模式（秒）")
    parser.add_argument("--install", action="store_true", help="将 config.py、hw_diag.py 与常驻按键测试 /main.py 写入主控 Flash")
    parser.add_argument("--json", action="store_true", help="输出原始 JSON 诊断报告")
    args = parser.parse_args()

    port = find_serial_port(args.port)
    fd = open_raw_serial(port)
    soft_reset_on_exit = False
    try:
        enter_raw_repl(fd)

        if args.install:
            c_sz = install_file(fd, CONFIG_PY, "/config.py")
            d_sz = install_file(fd, HW_DIAG_PY, "/hw_diag.py")
            msg = f"已写入主控 Flash: /config.py ({c_sz} B), /hw_diag.py ({d_sz} B)"
            if not args.no_boot_loop:
                m_sz = install_bytes(fd, BOOT_MAIN_PY.encode("utf-8"), "/main.py")
                msg += f", /main.py ({m_sz} B)"
                soft_reset_on_exit = True
            exec_raw(
                fd,
                "import sys\nsys.modules.pop('config', None)\nsys.modules.pop('hw_diag', None)\nimport config, hw_diag; print('INSTALL_OK')\n",
                timeout_s=5.0,
            )
            if not args.json:
                print(msg)
        else:
            # Load hw_diag source into RAM without touching Flash
            diag_src = HW_DIAG_PY.read_text(encoding="utf-8")
            exec_raw(fd, diag_src + "\n", timeout_s=10.0)
            has_main = exec_raw(
                fd,
                "import os\nprint('1' if 'main.py' in os.listdir('/') else '0')\n",
                timeout_s=5.0,
            ).strip()
            soft_reset_on_exit = (has_main == "1")

        if args.buttons is not None:
            if not args.json:
                print(
                    f"正在监控 SW1(开机键)=红灯, SW2(模式/档位键)=绿灯, 双键同按=蓝灯（共 {args.buttons} 秒）...",
                    flush=True,
                )
            prefix = "hw_diag." if args.install else ""
            exec_raw(
                fd,
                f"{prefix}watch_buttons({args.buttons})\n",
                timeout_s=args.buttons + 5.0,
                stream_prefix="BTN_EVENT ",
            )
            return 0

        prefix = "hw_diag." if args.install else ""
        fan_flag = "False" if args.no_fan else "True"
        rgb_flag = "False" if args.no_rgb else "True"
        rtc_init_flag = "False" if args.no_rtc_init else "True"
        lt = time.localtime()
        host_dt = (lt.tm_year, lt.tm_mon, lt.tm_mday, lt.tm_wday, lt.tm_hour, lt.tm_min, lt.tm_sec)
        timeout_s = 15.0 if args.no_fan else 25.0
        out = exec_raw(
            fd,
            f"import json\nprint('DIAG_JSON:' + json.dumps({prefix}run_all(fan_test={fan_flag}, rgb_test={rgb_flag}, host_dt={host_dt!r}, auto_init_rtc={rtc_init_flag})))\n",
            timeout_s=timeout_s,
        )
        json_line = next((ln for ln in out.splitlines() if ln.startswith("DIAG_JSON:")), None)
        if not json_line:
            raise RuntimeError(f"未收到 DIAG_JSON 输出，原始响应:\n{out}")
        report = json.loads(json_line[len("DIAG_JSON:") :])

        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print_report(port, report)
        return 0 if report.get("ok") else 1
    finally:
        exit_raw_repl(fd)
        if soft_reset_on_exit:
            try:
                os.write(fd, b"\x04")
                time.sleep(0.05)
            except OSError:
                pass
        os.close(fd)


if __name__ == "__main__":
    raise SystemExit(main())

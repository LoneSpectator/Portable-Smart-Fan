"""Minimal hardware bring-up diagnostics for Portable Smart Fan (Waveshare RP2040-BLE).

Safe to import on desktop Python for unit testing (hardware modules are imported lazily).
Compatible with MicroPython v1.29 on RP2040 both standalone (injected into RAM) and
installed alongside config.py on Flash.
"""

try:
    from config import (
        BLE_BAUD_RATE,
        PIN_BLE_RX,
        PIN_BLE_STATE,
        PIN_BLE_TX,
        PIN_BLE_UART_ID,
        PIN_BTN_GEAR,
        PIN_BTN_PWR_MODE,
        PIN_FAN_PWR_EN,
        PIN_FAN_PWM,
        PIN_FAN_TACH,
        PIN_RGB_ONBOARD,
        PIN_RTC_INT,
        PIN_RTC_SCL,
        PIN_RTC_SDA,
        PIN_VBUS_SENSE,
        PWM_FREQ_HZ,
        RTC_I2C_ADDR,
        RTC_I2C_ID,
    )
except ImportError:
    PIN_RTC_SDA = 0
    PIN_RTC_SCL = 1
    PIN_FAN_PWM = 2
    PIN_FAN_TACH = 3
    PIN_FAN_PWR_EN = 4
    PIN_RTC_INT = 5
    PIN_BTN_PWR_MODE = 7
    PIN_BTN_GEAR = 8
    RTC_I2C_ID = 0
    RTC_I2C_ADDR = 0x68
    PIN_BLE_STATE = 15
    PIN_RGB_ONBOARD = 16
    PIN_BLE_TX = 20
    PIN_BLE_RX = 21
    PIN_BLE_UART_ID = 1
    PIN_VBUS_SENSE = 29
    BLE_BAUD_RATE = 115200
    PWM_FREQ_HZ = 25000


def bcd_to_int(b):
    """Convert a single BCD-encoded byte to an integer."""
    return ((b >> 4) * 10) + (b & 0x0F)


def decode_ds323x_regs(time_7b, status_b, temp_2b):
    """Decode DS3231/DS3232 time (0x00..0x06), status (0x0F), and temperature (0x11..0x12)."""
    sec = bcd_to_int(time_7b[0] & 0x7F)
    minute = bcd_to_int(time_7b[1] & 0x7F)
    hour_raw = time_7b[2]
    if hour_raw & 0x40:
        hour = bcd_to_int(hour_raw & 0x1F)
        if hour_raw & 0x20:
            if hour < 12:
                hour += 12
        elif hour == 12:
            hour = 0
    else:
        hour = bcd_to_int(hour_raw & 0x3F)
    wday = bcd_to_int(time_7b[3] & 0x07)
    day = bcd_to_int(time_7b[4] & 0x3F)
    month = bcd_to_int(time_7b[5] & 0x1F)
    year = 2000 + bcd_to_int(time_7b[6])

    osf = bool(status_b & 0x80)
    msb = temp_2b[0] - 256 if temp_2b[0] >= 128 else temp_2b[0]
    temp_c = round(msb + (temp_2b[1] >> 6) * 0.25, 2)
    return {
        "datetime": (year, month, day, wday, hour, minute, sec),
        "osf": osf,
        "temp_c": temp_c,
    }


def parse_wsb01_lines(raw_text):
    """Parse KT6368A / WS-B01 AT command replies from UART text."""
    result = {
        "ack": False,
        "ble_name": None,
        "ble_mac": None,
        "spp_name": None,
        "ble_info": None,
        "lines": [],
    }
    if not raw_text:
        return result

    ack_prefixes = ("TM+", "TD+", "TB+", "TN+", "TS+", "OK", "ER+")
    for raw_line in raw_text.replace("\r", "\n").split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        result["lines"].append(line)
        if any(line.startswith(p) for p in ack_prefixes):
            result["ack"] = True
        if line.startswith("TM+") and result["ble_name"] is None:
            result["ble_name"] = line[3:]
        elif line.startswith("TB+") and result["ble_mac"] is None:
            result["ble_mac"] = line[3:]
        elif line.startswith("TD+") and result["spp_name"] is None:
            result["spp_name"] = line[3:]
        elif line.startswith("TN+") and result["ble_info"] is None:
            result["ble_info"] = line[3:]
    return result


def classify_carrier_pullups(pullup_hits):
    """Classify board topology from external pull-up detection under internal PULL_DOWN."""
    gp0 = bool(pullup_hits.get("GP0", False))
    gp1 = bool(pullup_hits.get("GP1", False))
    gp5 = bool(pullup_hits.get("GP5", False))
    gp3 = bool(pullup_hits.get("GP3", False))

    if gp0 and gp1 and gp5:
        return ("carrier_detected", "PASS", "检测到载板外部 3V3 上拉网络")
    if not (gp0 or gp1 or gp5 or gp3):
        return ("bare_rp2040_ble", "PASS", "裸核心板模式（未检测到载板外部上拉）")
    return ("partial_pullups", "WARN", "仅部分外部上拉生效，请检查核心板邮票孔虚焊")


def check_mcu():
    """Check RP2040 firmware, clock, Flash free space, die temperature, and VBUS/2 voltage."""
    import os
    import sys
    import machine

    uid_hex = "".join("{:02X}".format(b) for b in machine.unique_id())
    freq_hz = machine.freq()
    stat = os.statvfs("/")
    fs_free_kb = (stat[0] * stat[3]) // 1024

    temp_adc = machine.ADC(4)
    temp_sum = 0
    for _ in range(4):
        temp_sum += temp_adc.read_u16()
    temp_v = (temp_sum / 4.0) * 3.3 / 65535.0
    die_temp_c = round(27.0 - (temp_v - 0.706) / 0.001721, 1)

    # Clear any internal pull on GP29 before sampling onboard VBUS/2 divider
    machine.Pin(PIN_VBUS_SENSE, machine.Pin.IN)
    vbus_adc = machine.ADC(machine.Pin(PIN_VBUS_SENSE))
    vbus_sum = 0
    for _ in range(4):
        vbus_sum += vbus_adc.read_u16()
    vbus_v = round((vbus_sum / 4.0) * 3.3 / 65535.0 * 2.0, 2)

    status = "PASS" if 3.8 <= vbus_v <= 5.6 else "WARN"
    detail = "VBUS={:.2f}V, 内核={:.1f}°C, 可用Flash={}KB".format(vbus_v, die_temp_c, fs_free_kb)
    if status != "PASS":
        detail += "（VBUS 超出 3.8~5.6V 正常范围）"

    return {
        "status": status,
        "version": sys.version,
        "unique_id": uid_hex,
        "freq_hz": freq_hz,
        "fs_free_kb": fs_free_kb,
        "die_temp_c": die_temp_c,
        "vbus_v": vbus_v,
        "detail": detail,
    }


def check_pins():
    """Safely park fan outputs LOW, probe external 3V3 pull-ups, and verify button idle levels."""
    import time
    from machine import Pin

    # Keep power gate and PWM strictly LOW during checks
    Pin(PIN_FAN_PWR_EN, Pin.OUT, value=0)
    Pin(PIN_FAN_PWM, Pin.OUT, value=0)

    pullup_hits = {}
    pin_states = {}
    for gpio in (PIN_RTC_SDA, PIN_RTC_SCL, PIN_RTC_INT, PIN_FAN_TACH):
        p = Pin(gpio, Pin.IN, Pin.PULL_DOWN)
        time.sleep_ms(2)
        v_pd = p.value()
        p = Pin(gpio, Pin.IN, Pin.PULL_UP)
        time.sleep_ms(2)
        v_pu = p.value()
        if gpio == PIN_FAN_TACH:
            Pin(gpio, Pin.IN)
        name = "GP{}".format(gpio)
        pullup_hits[name] = (v_pd == 1)
        pin_states[name] = {"pd": v_pd, "pu": v_pu}

    sw1 = Pin(PIN_BTN_PWR_MODE, Pin.IN, Pin.PULL_UP)
    sw2 = Pin(PIN_BTN_GEAR, Pin.IN, Pin.PULL_UP)
    time.sleep_ms(2)
    sw1_val = sw1.value()
    sw2_val = sw2.value()

    topology, status, detail = classify_carrier_pullups(pullup_hits)
    stuck = []
    if sw1_val == 0:
        stuck.append("SW1(GP{})".format(PIN_BTN_PWR_MODE))
    if sw2_val == 0:
        stuck.append("SW2(GP{})".format(PIN_BTN_GEAR))
    if stuck:
        status = "WARN"
        detail += "；检测到 {} 空闲为低电平（可能被按下或对地短路）".format("/".join(stuck))
    else:
        detail += "；按键 SW1/SW2 空闲高电平正常"

    return {
        "status": status,
        "topology": topology,
        "pullup_hits": pullup_hits,
        "pin_states": pin_states,
        "sw1_idle": sw1_val,
        "sw2_idle": sw2_val,
        "detail": detail,
    }


def check_rgb(dwell_ms=180):
    """Briefly cycle onboard GP16 WS2812B through R -> G -> B -> OFF."""
    import time
    from machine import Pin
    import neopixel

    np = neopixel.NeoPixel(Pin(PIN_RGB_ONBOARD, Pin.OUT), 1)
    try:
        for color in ((48, 0, 0), (0, 48, 0), (0, 0, 48), (0, 0, 0)):
            np[0] = color
            np.write()
            if color != (0, 0, 0):
                time.sleep_ms(dwell_ms)
    finally:
        np[0] = (0, 0, 0)
        np.write()

    return {
        "status": "PASS",
        "pin": "GP{}".format(PIN_RGB_ONBOARD),
        "detail": "GP16 WS2812B 已依次闪烁 红→绿→蓝→灭（请肉眼确认）",
    }


def _uart_query(uart, cmd_bytes, wait_ms=120):
    import time

    while uart.any():
        uart.read()
    uart.write(cmd_bytes)
    time.sleep_ms(wait_ms)
    chunks = []
    while uart.any():
        data = uart.read()
        if data:
            chunks.append(data)
        time.sleep_ms(10)
    return b"".join(chunks).decode("utf-8", "ignore")


def check_ble():
    """Verify onboard WS-B01 (KT6368A) Bluetooth module over UART1 and GP15 STATE pin."""
    from machine import Pin, UART

    st_pin = Pin(PIN_BLE_STATE, Pin.IN)
    if st_pin.value() == 1:
        return {
            "status": "PASS",
            "connected": True,
            "baud": None,
            "ble_name": None,
            "ble_mac": None,
            "ble_info": None,
            "raw": "",
            "detail": "BLE 已连接手机（GP15=1 透传模式）",
        }

    bauds = (BLE_BAUD_RATE, 9600, 38400, 57600)
    raw_samples = {}

    for baud in bauds:
        uart = UART(
            PIN_BLE_UART_ID,
            baudrate=baud,
            tx=Pin(PIN_BLE_TX),
            rx=Pin(PIN_BLE_RX),
            timeout=120,
        )
        try:
            raw_parts = [
                _uart_query(uart, b"AT+TM\r\n", 120),
                _uart_query(uart, b"AT+TD\r\n", 100),
                _uart_query(uart, b"AT+TN\r\n", 100),
            ]
            raw = "\n".join(p for p in raw_parts if p)
            raw_samples[str(baud)] = raw
            parsed = parse_wsb01_lines(raw)
            if parsed["ack"]:
                status = "PASS" if baud == BLE_BAUD_RATE else "WARN"
                name_str = parsed["ble_name"] or "?"
                mac_str = parsed["ble_mac"] or "?"
                detail = "WS-B01 响应正常 @ {}bps (名称={}, MAC={})".format(baud, name_str, mac_str)
                if baud != BLE_BAUD_RATE:
                    detail += "（与目标 {}bps 不一致）".format(BLE_BAUD_RATE)
                return {
                    "status": status,
                    "connected": False,
                    "baud": baud,
                    "ble_name": parsed["ble_name"],
                    "ble_mac": parsed["ble_mac"],
                    "ble_info": parsed["ble_info"],
                    "raw": raw,
                    "detail": detail,
                }
        finally:
            try:
                uart.deinit()
            except Exception:
                pass

    # Fallback: soft reset WS-B01 to capture boot banner TM+/TD+/TN+
    for baud in (BLE_BAUD_RATE, 9600):
        uart = UART(
            PIN_BLE_UART_ID,
            baudrate=baud,
            tx=Pin(PIN_BLE_TX),
            rx=Pin(PIN_BLE_RX),
            timeout=200,
        )
        try:
            raw = _uart_query(uart, b"AT+CZ\r\n", 350)
            raw_samples["reset_{}".format(baud)] = raw
            parsed = parse_wsb01_lines(raw)
            if parsed["ack"]:
                status = "PASS" if baud == BLE_BAUD_RATE else "WARN"
                detail = "WS-B01 复位响应正常 @ {}bps (名称={}, MAC={})".format(
                    baud, parsed["ble_name"] or "?", parsed["ble_mac"] or "?"
                )
                return {
                    "status": status,
                    "connected": False,
                    "baud": baud,
                    "ble_name": parsed["ble_name"],
                    "ble_mac": parsed["ble_mac"],
                    "ble_info": parsed["ble_info"],
                    "raw": raw,
                    "detail": detail,
                }
        finally:
            try:
                uart.deinit()
            except Exception:
                pass

    return {
        "status": "FAIL",
        "connected": False,
        "baud": None,
        "ble_name": None,
        "ble_mac": None,
        "ble_info": None,
        "raw": str(raw_samples),
        "detail": "WS-B01 在 115200/9600/38400/57600bps 下均无 AT 响应",
    }


def check_rtc():
    """Scan I2C0 for optional DS3231/DS3232 (0x68) and check internal RTC fallback."""
    from machine import I2C, Pin, RTC

    Pin(PIN_RTC_SDA, Pin.IN, Pin.PULL_UP)
    Pin(PIN_RTC_SCL, Pin.IN, Pin.PULL_UP)
    i2c = I2C(RTC_I2C_ID, sda=Pin(PIN_RTC_SDA), scl=Pin(PIN_RTC_SCL), freq=100000)
    addrs = i2c.scan()
    hex_addrs = [hex(a) for a in addrs]

    if RTC_I2C_ADDR in addrs:
        t7 = i2c.readfrom_mem(RTC_I2C_ADDR, 0x00, 7)
        st = i2c.readfrom_mem(RTC_I2C_ADDR, 0x0F, 1)[0]
        tp = i2c.readfrom_mem(RTC_I2C_ADDR, 0x11, 2)
        dec = decode_ds323x_regs(t7, st, tp)
        int_val = Pin(PIN_RTC_INT, Pin.IN, Pin.PULL_UP).value()
        dt = dec["datetime"]
        detail = "DS323x(0x68) 正常: {:04d}-{:02d}-{:02d} {:02d}:{:02d}:{:02d}, 温度={:.2f}°C, OSF={}, INT={}".format(
            dt[0], dt[1], dt[2], dt[4], dt[5], dt[6], dec["temp_c"], int(dec["osf"]), int_val
        )
        return {
            "status": "PASS",
            "detected": True,
            "i2c_addrs": hex_addrs,
            "datetime": list(dt),
            "temp_c": dec["temp_c"],
            "osf": dec["osf"],
            "int_pin": int_val,
            "detail": detail,
        }

    internal_dt = RTC().datetime()
    return {
        "status": "SKIP",
        "detected": False,
        "i2c_addrs": hex_addrs,
        "datetime": list(internal_dt),
        "detail": "未接入外置 DS3231/DS3232 (0x68)，内置 RTC 可用",
    }


def check_fan(duties=(0, 35, 70), settle_ms=1200, sample_ms=600):
    """Briefly pulse GP4 high-side switch & GP2 25kHz PWM and measure GP3 TACH RPM."""
    import time
    from machine import PWM, Pin

    pwr = Pin(PIN_FAN_PWR_EN, Pin.OUT, value=0)
    pwm = PWM(Pin(PIN_FAN_PWM))
    pwm.freq(PWM_FREQ_HZ)
    pwm.duty_u16(0)
    tach = Pin(PIN_FAN_TACH, Pin.IN, Pin.PULL_UP)

    cnt = [0]

    def _on_fall(_pin):
        cnt[0] += 1

    tach.irq(trigger=Pin.IRQ_FALLING, handler=_on_fall)
    samples = []
    try:
        pwr.value(1)
        for duty in duties:
            pwm.duty_u16(int(duty * 65535 // 100))
            time.sleep_ms(settle_ms)
            cnt[0] = 0
            time.sleep_ms(sample_ms)
            rpm = int((cnt[0] / 2.0) * (60000.0 / sample_ms))
            samples.append([duty, rpm])
    finally:
        tach.irq(handler=None)
        pwm.duty_u16(0)
        pwm.deinit()
        Pin(PIN_FAN_PWM, Pin.OUT, value=0)
        pwr.value(0)

    max_rpm = max(r for _, r in samples) if samples else 0
    if max_rpm > 0:
        summary = ", ".join("{}%->{}RPM".format(d, r) for d, r in samples)
        return {
            "status": "PASS",
            "samples": samples,
            "max_rpm": max_rpm,
            "detail": "风扇响应正常: " + summary,
        }
    return {
        "status": "SKIP",
        "samples": samples,
        "max_rpm": 0,
        "detail": "25kHz PWM 与 GP4 高边驱动已输出；TACH=0 RPM（未接 12V/风扇）",
    }


def watch_buttons(duration_s=10):
    """Interactive SW1/SW2 test printing state transitions and driving GP16 RGB feedback."""
    import json
    import time
    from machine import Pin
    import neopixel

    sw1 = Pin(PIN_BTN_PWR_MODE, Pin.IN, Pin.PULL_UP)
    sw2 = Pin(PIN_BTN_GEAR, Pin.IN, Pin.PULL_UP)
    np = neopixel.NeoPixel(Pin(PIN_RGB_ONBOARD, Pin.OUT), 1)

    t0 = time.ticks_ms()
    end_ms = duration_s * 1000
    last = None
    try:
        while time.ticks_diff(time.ticks_ms(), t0) < end_ms:
            s1 = 1 if sw1.value() == 0 else 0
            s2 = 1 if sw2.value() == 0 else 0
            cur = (s1, s2)
            if cur != last:
                last = cur
                if s1 and s2:
                    np[0] = (48, 0, 48)
                elif s1:
                    np[0] = (0, 48, 0)
                elif s2:
                    np[0] = (0, 0, 48)
                else:
                    np[0] = (0, 0, 0)
                np.write()
                ev = {
                    "sw1": bool(s1),
                    "sw2": bool(s2),
                    "t_ms": time.ticks_diff(time.ticks_ms(), t0),
                }
                print("BTN_EVENT " + json.dumps(ev))
            time.sleep_ms(20)
    finally:
        np[0] = (0, 0, 0)
        np.write()


def run_all(fan_test=True, rgb_test=True):
    """Run all hardware checks and return a structured JSON-serializable report."""
    checks = {}
    checks["mcu"] = check_mcu()
    checks["pins"] = check_pins()
    if rgb_test:
        checks["rgb"] = check_rgb()
    checks["ble"] = check_ble()
    checks["rtc"] = check_rtc()
    if fan_test:
        checks["fan"] = check_fan()

    ok = all(item.get("status") != "FAIL" for item in checks.values())
    return {"ok": ok, "checks": checks}

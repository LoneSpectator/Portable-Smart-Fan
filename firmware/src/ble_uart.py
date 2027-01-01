"""Waveshare WS-B01 (KT6368A) Bluetooth 5.1 UART1 service & JSON protocol dispatcher."""

import json

from config import (
    BLE_BAUD_RATE,
    DEFAULT_BLE_NAME,
    MAX_SCHEDULES,
    MODE_CUSTOM,
    PAIRING_DURATION_MS,
    PIN_BLE_RX,
    PIN_BLE_STATE,
    PIN_BLE_TX,
    PIN_BLE_UART_ID,
)
from storage import sanitize_ble_name, sanitize_curve, sanitize_schedule

_AT_PREFIXES = ("OK", "ER+", "TM+", "TD+", "TB+", "TN+", "T4+", "TS+")


def _ticks_diff(a, b):
    try:
        import time

        if hasattr(time, "ticks_diff"):
            return time.ticks_diff(a, b)
    except ImportError:
        pass
    return a - b


class BleUartService:
    """Manages UART1 link to WS-B01 BLE module and newline-delimited JSON commands.

    CRITICAL WS-B01 RULES:
    - Never issue AT+CT (alters UART baud rate).
    - Only issue AT commands while GP15 == 0 (disconnected).
    - Guard against ER+7 by waiting for the first valid JSON command (sync) before
      streaming 2 Hz telemetry notifications.
    """

    def __init__(self, store, engine, scheduler, calibrator=None, rtc=None, rgb=None, fan=None):
        self.store = store
        self.engine = engine
        self.scheduler = scheduler
        self.calibrator = calibrator
        self.rtc = rtc
        self.rgb = rgb
        self.fan = fan

        self.uart_id = PIN_BLE_UART_ID
        self.baud = BLE_BAUD_RATE
        self.tx_pin = PIN_BLE_TX
        self.rx_pin = PIN_BLE_RX
        self.state_pin = PIN_BLE_STATE

        self._uart = None
        self._state_io = None
        self._rx_buf = bytearray()
        self._last_connected = False
        self.notify_ready = False
        self.pairing_until_ms = None
        self._pending_rename = None
        self._last_tele_ms = 0
        self._reported_rtc_sync = False
        self._last_standby_radio = None
        self._out_log = None  # Optional test hook list

    def init_hardware(self):
        from machine import Pin, UART

        self._state_io = Pin(self.state_pin, Pin.IN)
        self._uart = UART(
            self.uart_id,
            baudrate=self.baud,
            tx=Pin(self.tx_pin),
            rx=Pin(self.rx_pin),
            timeout=50,
            rxbuf=1024,
        )
        self._last_connected = self.is_connected()

    @property
    def is_connected_flag(self):
        return self._last_connected

    def is_connected(self):
        if self._state_io is None:
            return self._last_connected
        return self._state_io.value() == 1

    def is_pairing(self, now_ms):
        if self.pairing_until_ms is None:
            return False
        if _ticks_diff(self.pairing_until_ms, now_ms) > 0:
            return True
        self.pairing_until_ms = None
        return False

    def _send_at(self, cmd_str, wait_ms=120):
        if self._uart is None or self.is_connected():
            return ""
        try:
            import time

            while self._uart.any():
                self._uart.read()
            self._uart.write((cmd_str + "\r\n").encode("utf-8"))
            time.sleep_ms(wait_ms)
            chunks = []
            while self._uart.any():
                d = self._uart.read()
                if d:
                    chunks.append(d)
                time.sleep_ms(10)
            return b"".join(chunks).decode("utf-8", "ignore")
        except Exception:
            return ""

    def init_module(self):
        """Ensure WS-B01 BLE name matches store.state['name'] and BLE radio is enabled."""
        if self._uart is None or self.is_connected():
            return False
        target = sanitize_ble_name(self.store.state.get("name", DEFAULT_BLE_NAME))
        resp = self._send_at("AT+TM", wait_ms=140)
        cur_name = None
        for line in resp.replace("\r", "\n").split("\n"):
            line = line.strip()
            if line.startswith("TM+"):
                cur_name = line[3:]
                break
        if cur_name != target:
            self._send_at("AT+BM" + target, wait_ms=140)
            self._send_at("AT+B401", wait_ms=120)
            self._send_at("AT+CZ", wait_ms=300)
        return True

    def enter_pairing_mode(self, now_ms):
        """Enable fast discoverable BLE advertising for 60s and start rainbow flow."""
        self.pairing_until_ms = now_ms + PAIRING_DURATION_MS
        self._last_standby_radio = True
        if not self.is_connected() and self._uart is not None:
            self._send_at("AT+B401", wait_ms=100)
            self._send_at("AT+CZ", wait_ms=260)

    def apply_standby_policy(self, standby_ble, is_standby):
        """Enable/disable WS-B01 BLE stack on entering/exiting standby."""
        if self.is_connected():
            return
        want_radio = True if (not is_standby or standby_ble or self.pairing_until_ms is not None) else False
        if want_radio == self._last_standby_radio:
            return
        self._last_standby_radio = want_radio
        if self._uart is None:
            return
        self._send_at("AT+B401" if want_radio else "AT+B400", wait_ms=100)

    def _emit_frame(self, payload):
        line = json.dumps(payload, separators=(",", ":")) + "\n"
        if self._out_log is not None:
            self._out_log.append(payload)
        if self._uart is not None and self.is_connected() and self.notify_ready:
            try:
                self._uart.write(line.encode("utf-8"))
            except Exception:
                pass

    def send_event(self, event_dict):
        self._emit_frame(event_dict)

    def build_state_frame(self):
        st = self.store.state
        fan = st["fan"]
        return {
            "t": "state",
            "on": 1 if st["on"] else 0,
            "m": int(st["m"]),
            "gears": [int(x) for x in st["gears"]],
            "stepless": [1 if x else 0 for x in st["stepless"]],
            "speeds": [int(x) for x in st["speeds"]],
            "oscPer": int(st["oscPer"]),
            "ledMode": st["ledMode"],
            "slotMask": self.engine.slot_mask(),
            "fan": {
                "minPwm": int(fan["minPwm"]),
                "maxPwm": int(fan["maxPwm"]),
                "stopCut": 1 if fan.get("stopCut") else 0,
                "maxRpm": int(fan.get("maxRpm", 1800)),
            },
            "standbyBle": 1 if st["standbyBle"] else 0,
            "cd": self.scheduler.countdown_pair(),
            "rtcSync": 1 if (self.rtc and self.rtc.synced) else 0,
            "name": st["name"],
        }

    def build_curve_frame(self, slot_num):
        idx = max(0, min(3, int(slot_num) - 1))
        data = self.store.state["curves"][idx]
        return {"t": "curve", "slot": idx + 1, "data": data}

    def build_scheds_frame(self):
        return {"t": "scheds", "list": self.store.state.get("scheds", [])}

    def send_full_sync(self):
        self.send_state()
        for slot_num in range(1, 5):
            self._emit_frame(self.build_curve_frame(slot_num))
        self._emit_frame(self.build_scheds_frame())

    def send_state(self, time_ok=None, seq=None):
        frame = self.build_state_frame()
        if time_ok is not None:
            # A rejected sync can leave the existing clock trustworthy.
            frame["timeOk"] = 1 if time_ok else 0
            if type(seq) is int and 1 <= seq <= 65535:
                frame["seq"] = seq
        self._reported_rtc_sync = bool(frame["rtcSync"])
        self._emit_frame(frame)

    def set_power(self, on, now_ms, manual=False):
        """Apply button, BLE and timer transitions before sending any notifications."""
        self.engine.set_power(on, now_ms)
        if manual:
            self.scheduler.cancel_countdown()
        if not on:
            if self.fan is not None:
                self.fan.power_off()
            if self.calibrator is not None and self.calibrator.is_running:
                self.send_event(self.calibrator.cancel())

    def _next_sched_id(self):
        existing = [int(x.get("id", 0)) for x in self.store.state.get("scheds", [])]
        return (max(existing) + 1) if existing else 1

    def handle_command(self, msg, now_ms):
        """Dispatch one decoded JSON command dict from phone client."""
        if not isinstance(msg, dict):
            return
        cmd = msg.get("cmd")
        if not cmd:
            return

        # First valid JSON command confirms GATT Notify is enabled (avoids ER+7)
        self.notify_ready = True
        st = self.store.state

        if cmd == "sync":
            self.send_full_sync()
            return

        if cmd == "time":
            ok = self.rtc is not None and self.rtc.set_datetime(msg.get("dt"))
            self.send_state(time_ok=ok, seq=msg.get("seq"))
            return

        # User-triggered control commands wake sleep LED
        if self.rgb is not None and cmd in ("pwr", "mode", "spd", "osc", "led", "curve", "cd", "sched_put", "sched_en", "fan", "cal"):
            self.rgb.notify_activity(now_ms)

        if cmd == "pwr":
            want = bool(msg.get("on", False))
            self.set_power(want, now_ms, manual=True)
            self.send_state()
        elif cmd == "mode":
            m = msg.get("m", st["m"])
            g = msg.get("g")
            self.engine.set_mode_and_gear(m, g, now_ms)
            self.send_state()
        elif cmd == "spd":
            m = msg.get("m", st["m"])
            v = msg.get("v", 50)
            self.engine.set_stepless_speed(m, v, now_ms)
        elif cmd == "osc":
            per = max(3, min(12, int(round(float(msg.get("per", 6))))))
            st["oscPer"] = per
            self.store.mark_dirty(now_ms)
        elif cmd == "led":
            mode = msg.get("mode")
            if mode in ("always", "sleep"):
                st["ledMode"] = mode
                self.store.mark_dirty(now_ms)
            self.send_state()
        elif cmd == "curve":
            slot = max(1, min(4, int(msg.get("slot", 1))))
            data_raw = msg.get("data")
            norm = None if data_raw is None else sanitize_curve(data_raw)
            st["curves"][slot - 1] = norm
            if norm is None and st["m"] == MODE_CUSTOM and not self.engine.filled_curve_slots():
                st["m"] = 0
            self.store.mark_dirty(now_ms)
            self._emit_frame(self.build_curve_frame(slot))
            self.send_state()
        elif cmd == "cd":
            sec = int(msg.get("sec", 0))
            if sec <= 0:
                self.scheduler.cancel_countdown()
            else:
                self.scheduler.start_countdown(sec, st["on"], now_ms)
            self.send_state()
        elif cmd == "sched_put":
            raw_item = msg.get("item")
            if isinstance(raw_item, dict):
                scheds = st["scheds"]
                raw_id = raw_item.get("id")
                target_idx = -1
                if raw_id is not None:
                    for i, s in enumerate(scheds):
                        if s.get("id") == raw_id:
                            target_idx = i
                            break
                fallback_id = raw_id if raw_id is not None else self._next_sched_id()
                norm = sanitize_schedule(raw_item, fallback_id=fallback_id)
                if norm is not None:
                    if target_idx >= 0:
                        scheds[target_idx] = norm
                    elif len(scheds) < MAX_SCHEDULES:
                        scheds.append(norm)
                    self.store.mark_dirty(now_ms)
            self._emit_frame(self.build_scheds_frame())
        elif cmd == "sched_del":
            sid = msg.get("id")
            st["scheds"] = [s for s in st["scheds"] if s.get("id") != sid]
            self.store.mark_dirty(now_ms)
            self._emit_frame(self.build_scheds_frame())
        elif cmd == "sched_en":
            sid = msg.get("id")
            en = 1 if msg.get("en") else 0
            for s in st["scheds"]:
                if s.get("id") == sid:
                    s["en"] = en
                    self.store.mark_dirty(now_ms)
                    break
            self._emit_frame(self.build_scheds_frame())
        elif cmd == "fan":
            if "stopCut" in msg:
                st["fan"]["stopCut"] = bool(msg["stopCut"])
                self.store.mark_dirty(now_ms)
            self.send_state()
        elif cmd == "cal":
            if self.calibrator is None:
                return
            act = msg.get("act")
            if act == "start":
                self.engine.set_power(True, now_ms)
                ev = self.calibrator.start(now_ms)
                self._emit_frame(ev)
                self.send_state()
            elif act == "cancel":
                ev = self.calibrator.cancel()
                if ev:
                    self._emit_frame(ev)
        elif cmd == "sys":
            if msg.get("reset"):
                # Park the outputs before the synchronous Flash write.
                self.set_power(False, now_ms, manual=True)
                new_state = self.store.reset_factory()
                if self.fan is not None:
                    self.fan.apply_profile(new_state["fan"])
                self._pending_rename = new_state["name"]
                self.send_full_sync()
                return
            if "standbyBle" in msg:
                st["standbyBle"] = bool(msg["standbyBle"])
                self.store.mark_dirty(now_ms)
            if "name" in msg:
                new_name = sanitize_ble_name(msg["name"])
                st["name"] = new_name
                self._pending_rename = new_name
                self.store.mark_dirty(now_ms)
            self.send_state()

    def _consume_line(self, raw_line, now_ms):
        line = raw_line.strip()
        if not line:
            return
        if line.startswith("ER+7"):
            self.notify_ready = False
            return
        if any(line.startswith(p) for p in _AT_PREFIXES):
            return
        if not line.startswith("{"):
            return
        try:
            obj = json.loads(line)
        except Exception:
            return
        self.handle_command(obj, now_ms)

    def feed_bytes(self, data, now_ms):
        """Feed raw UART RX bytes into line buffer and dispatch complete JSON frames."""
        if not data:
            return
        self._rx_buf.extend(data)
        if len(self._rx_buf) > 2048:
            # Guard against runaway noise without newline
            self._rx_buf = bytearray()
            return
        while True:
            nl = self._rx_buf.find(b"\n")
            if nl < 0:
                break
            raw = bytes(self._rx_buf[:nl])
            # MicroPython bytearray supports slicing, but not slice deletion.
            self._rx_buf = self._rx_buf[nl + 1 :]
            try:
                text = raw.decode("utf-8", "ignore")
            except Exception:
                continue
            self._consume_line(text, now_ms)

    def poll(self, logical_pct, rpm, stalled, dt, now_ms):
        """Check connection edges, parse UART1 RX, and emit 2 Hz telemetry when ready."""
        connected = self.is_connected()
        if connected and not self._last_connected:
            # Connected edge: wait for sync before sending notifications (ER+7 guard)
            self.notify_ready = False
            self._rx_buf = bytearray()
            if self.pairing_until_ms is not None:
                self.pairing_until_ms = None
                if self.rgb is not None:
                    self.rgb.notify_ble_connected(now_ms)
        elif not connected and self._last_connected:
            # Disconnected edge: apply any queued BLE rename safely in AT mode
            self.notify_ready = False
            self._rx_buf = bytearray()
            if self._pending_rename:
                name_to_apply = self._pending_rename
                self._pending_rename = None
                self._send_at("AT+BM" + name_to_apply, wait_ms=140)
                self._send_at("AT+B401", wait_ms=100)
                self._send_at("AT+CZ", wait_ms=260)
        self._last_connected = connected

        if self._uart is not None and self._uart.any():
            data = self._uart.read()
            self.feed_bytes(data, now_ms)

        if connected and self.notify_ready and _ticks_diff(now_ms, self._last_tele_ms) >= 500:
            self._last_tele_ms = now_ms
            # A time or power command may have changed the state during this poll.
            if self.rtc is not None:
                dt = self.rtc.get_datetime(now_ms) if self.rtc.synced else None
                if self._reported_rtc_sync and not self.rtc.synced:
                    self.send_state()
            if not self.store.state["on"]:
                logical_pct, rpm, stalled = 0, 0, False
            nxt = self.scheduler.compute_nearest_action(dt, self.store.state["on"])
            self._emit_frame({
                "t": "tele",
                "rtcSync": 1 if (self.rtc and self.rtc.synced) else 0,
                "on": 1 if self.store.state["on"] else 0,
                "m": int(self.store.state["m"]),
                "g": int(self.engine.current_gear()),
                "out": int(round(logical_pct)),
                "rpm": int(rpm),
                "stall": 1 if stalled else 0,
                "cd": self.scheduler.countdown_pair(),
                "nxt": nxt,
            })

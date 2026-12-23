"""Main control loop for SmartFan on Waveshare RP2040-BLE (MicroPython)."""

import time
from machine import Pin

from ble_uart import BleUartService
from buttons import (
    DualButtonController,
    EVT_BLE_PAIR,
    EVT_NEXT_GEAR,
    EVT_NEXT_MODE,
    EVT_POWER_TOGGLE,
)
from calibration import FanCalibrator
from config import PIN_BTN_GEAR, PIN_BTN_PWR_MODE
from fan_driver import FanDriver
from modes import WindEngine
from rgb_led import RgbIndicator
from rtc_clock import RtcClock
from scheduler import TimerScheduler
from storage import ConfigStore


def main():
    """Initialize hardware drivers and run the 50 Hz active / 20 Hz standby loop."""
    store = ConfigStore()
    store.load()
    # Cold power-on / reset always starts OFF / Standby (12V stays on via internal UPS)
    store.state["on"] = False

    sw1 = Pin(PIN_BTN_PWR_MODE, Pin.IN, Pin.PULL_UP)
    sw2 = Pin(PIN_BTN_GEAR, Pin.IN, Pin.PULL_UP)

    buttons = DualButtonController()
    engine = WindEngine(store)
    scheduler = TimerScheduler(store)
    fan = FanDriver()
    fan.init_hardware(store.state["fan"])
    calibrator = FanCalibrator(store)
    rtc = RtcClock()
    rtc.detect()
    rgb = RgbIndicator()
    rgb.init_hardware()
    ble = BleUartService(store, engine, scheduler, calibrator, rtc, rgb)
    ble.init_hardware()
    ble.init_module()

    now_ms = time.ticks_ms()
    last_sec_ms = now_ms
    rgb.notify_activity(now_ms)

    while True:
        now_ms = time.ticks_ms()
        dt = rtc.get_datetime(now_ms)

        # 1. Sample dual physical buttons (active-LOW)
        events = buttons.update(sw1.value() == 0, sw2.value() == 0, now_ms)
        if events:
            rgb.notify_activity(now_ms)
            for ev in events:
                if ev == EVT_POWER_TOGGLE:
                    new_on = engine.toggle_power(now_ms)
                    scheduler.cancel_countdown()
                    if not new_on and calibrator.is_running:
                        cal_ev = calibrator.cancel()
                        if cal_ev:
                            ble.send_event(cal_ev)
                    ble.send_state()
                elif ev == EVT_NEXT_MODE:
                    if store.state["on"]:
                        engine.next_mode(now_ms)
                        ble.send_state()
                elif ev == EVT_NEXT_GEAR:
                    if store.state["on"]:
                        engine.next_gear(now_ms)
                        ble.send_state()
                elif ev == EVT_BLE_PAIR:
                    ble.enter_pairing_mode(now_ms)

        # 2. Evaluate countdown & schedules once per elapsed second
        sec_diff = time.ticks_diff(now_ms, last_sec_ms)
        if sec_diff >= 1000:
            elapsed_s = sec_diff // 1000
            last_sec_ms = time.ticks_add(last_sec_ms, elapsed_s * 1000)
            sched_pwr, sched_dirty = scheduler.tick_second(elapsed_s, dt, store.state["on"])
            if sched_dirty:
                store.mark_dirty(now_ms)
                ble.send_event(ble.build_scheds_frame())
            if sched_pwr is not None and sched_pwr != store.state["on"]:
                engine.set_power(sched_pwr, now_ms)
                rgb.notify_activity(now_ms)
                ble.send_state()

        # 3. Drive fan PWM / MOSFET, read TACH RPM, and check stall / calibration
        rpm = fan.read_rpm(now_ms)
        stalled = False
        logical_pct = 0.0
        if calibrator.is_running:
            pwm_ovr, cal_ev = calibrator.step(rpm, now_ms)
            if pwm_ovr is not None:
                fan.set_raw_pwm(pwm_ovr, force_power_on=True)
                logical_pct = float(pwm_ovr)
            if cal_ev is not None:
                ble.send_event(cal_ev)
                if cal_ev.get("st") in ("done", "err", "cancel"):
                    rgb.notify_activity(now_ms)
                    ble.send_state()
        elif store.state["on"]:
            logical_pct = engine.compute_logical_speed(now_ms)
            applied_pwm = fan.set_logical_speed(logical_pct, store.state["fan"], now_ms)
            stalled = fan.detect_stall(
                applied_pwm, rpm, now_ms, min_pwm=store.state["fan"].get("minPwm", 20)
            )
        else:
            fan.power_off()

        # 4. Poll WS-B01 UART1 BLE commands & 2 Hz telemetry
        pairing = ble.is_pairing(now_ms)
        ble.apply_standby_policy(store.state["standbyBle"], not store.state["on"])
        ble.poll(logical_pct, rpm, stalled, dt, now_ms)

        # 5. Update GP16 WS2812B indicator & debounced Flash writes
        rgb.update(
            store.state,
            engine.current_brightness(),
            pairing,
            stalled,
            now_ms,
            calibrating=calibrator.is_running,
        )
        store.tick(now_ms)

        # 50 Hz active / 20 Hz idle standby (keeps buttons snappy and USB CDC responsive)
        active_loop = store.state["on"] or pairing or calibrator.is_running or ble.is_connected_flag
        time.sleep_ms(20 if active_loop else 50)


if __name__ == "__main__":
    main()

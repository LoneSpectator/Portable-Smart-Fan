"""Main control loop skeleton for the Portable Smart Fan on RP2040-BLE (MicroPython)."""

from ble_uart import BleUartService
from buttons import DualButtonController
from calibration import FanCalibrator
from fan_driver import FanDriver
from modes import WindEngine
from rgb_led import RgbIndicator
from rtc_clock import RtcClock
from storage import ConfigStore


def main():
    """Initialize hardware drivers and run the 50 Hz active / lightsleep standby loop."""
    store = ConfigStore()
    store.load()

    buttons = DualButtonController()
    engine = WindEngine(store)
    fan = FanDriver()
    calibrator = FanCalibrator(store)
    rtc = RtcClock()
    rtc.detect()
    rgb = RgbIndicator()
    ble = BleUartService(store, engine, calibrator, rtc)

    # TODO: Initialize WS-B01 AT parameters, apply FanProfile, register GP5/GP7/GP15 wake IRQs,
    # and enter main loop:
    # Active (state["on"] == True):
    #   1. Sample dual buttons -> power / mode / gear / BLE pair
    #   2. Check countdown offMin timer -> transition to standby if expired
    #   3. Sample TACH RPM & detect stall; run FanCalibrator sweep or WindEngine -> FanDriver PWM
    #   4. Poll BLE commands (incl. time/timer/standbyBle) & stream 2 Hz telemetry
    #   5. Refresh WS2812B RGB status indicator & debounced Flash writes
    # Standby (state["on"] == False):
    #   - MOSFET off, RGB off, apply ble.apply_standby_policy(timer["standbyBle"], True)
    #   - Light-sleep polling GP7 button, GP15 BLE link, and GP5 DS323x INT / internal RTC wake
    _ = (buttons, engine, fan, calibrator, rtc, rgb, ble)


if __name__ == "__main__":
    main()

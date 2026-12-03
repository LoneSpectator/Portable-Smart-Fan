"""Main control loop skeleton for the Portable Smart Fan on RP2040-BLE (MicroPython)."""

from ble_uart import BleUartService
from buttons import DualButtonController
from calibration import FanCalibrator
from fan_driver import FanDriver
from modes import WindEngine
from rgb_led import RgbIndicator
from storage import ConfigStore


def main():
    """Initialize hardware drivers and run the 50 Hz control loop."""
    store = ConfigStore()
    store.load()

    buttons = DualButtonController()
    engine = WindEngine(store)
    fan = FanDriver()
    calibrator = FanCalibrator(store)
    rgb = RgbIndicator()
    ble = BleUartService(store, engine, calibrator)

    # TODO: Initialize WS-B01 AT parameters, apply FanProfile, and enter 20 ms tick loop:
    # 1. Sample dual buttons -> toggle power / cycle mode / step gear / BLE pair
    # 2. Sample TACH RPM & detect stall; if calibrator.is_running, drive raw sweep & emit progress
    # 3. Otherwise evaluate WindEngine logical speed -> map through FanProfile -> FanDriver PWM
    # 4. Poll UART1 BLE commands (including fan/cal) & stream 2 Hz telemetry
    # 5. Refresh single high-brightness WS2812B RGB status indicator (incl. stall alert)
    # 6. Flush debounced Flash state writes
    _ = (buttons, engine, fan, calibrator, rgb, ble)


if __name__ == "__main__":
    main()

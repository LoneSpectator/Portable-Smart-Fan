"""Waveshare WS-B01 Bluetooth 5.1 UART1 service skeleton (AT setup & JSON framing)."""

from config import BLE_BAUD_RATE, PIN_BLE_RX, PIN_BLE_STATE, PIN_BLE_TX, PIN_BLE_UART_ID


class BleUartService:
    """Manages UART1 link to WS-B01 BLE module and newline-delimited JSON commands."""

    def __init__(self, store, engine, calibrator=None, rtc=None):
        self.store = store
        self.engine = engine
        self.calibrator = calibrator
        self.rtc = rtc
        self.uart_id = PIN_BLE_UART_ID
        self.baud = BLE_BAUD_RATE
        self.tx_pin = PIN_BLE_TX
        self.rx_pin = PIN_BLE_RX
        self.state_pin = PIN_BLE_STATE

    def init_module(self):
        """Verify/configure BLE broadcast name and fast advertising via AT commands."""
        # TODO: Send AT+TM / AT+BM<name> / AT+UT00 while GP15 == 0.
        pass

    def enter_pairing_mode(self, now_ms):
        """Force-cycle BLE radio and enter fast discoverable advertising."""
        # TODO: Issue AT+B400 / AT+UT00 / AT+B401 / AT+CZ sequence.
        _ = now_ms

    def apply_standby_policy(self, standby_ble, is_standby):
        """Control WS-B01 radio state when entering/exiting standby."""
        # TODO: If is_standby and standby_ble -> AT+CL01 + AT+UT04 (low-power slow adv);
        #       if is_standby and not standby_ble -> AT+B400 (radio off);
        #       on wake -> AT+CL00 + AT+B401 + AT+UT00.
        _ = (standby_ble, is_standby)

    def send_event(self, event_dict):
        """Emit an asynchronous JSON event frame (e.g., calibration progress) when subscribed."""
        # TODO: Serialize compact JSON + "\n" when notify_ready is True.
        _ = event_dict

    def poll(self, logical_pct, hardware_pwm, rpm, stalled, now_ms):
        """Poll UART1 RX commands (sync/pwr/mode/const/osc/scene/curve/led/fan/cal/time/timer/sys)
        and stream 2 Hz telemetry.
        """
        # TODO: Parse JSON lines, filter WS-B01 ER+7/AT replies, dispatch commands & tele.
        _ = (logical_pct, hardware_pwm, rpm, stalled, now_ms)

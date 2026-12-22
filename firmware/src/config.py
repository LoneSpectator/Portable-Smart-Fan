"""Hardware pinout, mode definitions, fan presets, and default state schema for RP2040-BLE."""

# --- External Carrier Pins (from 14 exposed GPIOs on P1) ---
PIN_RTC_SDA = 0        # GP0 -> Optional DS3231/DS3232 CR1220 module SDA (I2C0)
PIN_RTC_SCL = 1        # GP1 -> Optional DS3231/DS3232 CR1220 module SCL (I2C0)
PIN_FAN_PWM = 2        # GP2 -> 5V open-drain buffer -> 4-pin fan Pin 4 (PWM)
PIN_FAN_TACH = 3       # GP3 <- 4-pin fan Pin 3 (TACH, 2.2k pull-up to 3V3)
PIN_FAN_PWR_EN = 4     # GP4 -> High-side >=2A 12V P-MOSFET switch enable
PIN_RTC_INT = 5        # GP5 <- Optional DS3231/DS3232 INT active-LOW wake interrupt
# GP6 is spare; the design reuses the onboard RP2040-BLE WS2812B LED on GP16.
PIN_BTN_PWR_MODE = 7   # GP7 <- Power (long >=3s) / Mode cycle (short) / Wake
PIN_BTN_GEAR = 8       # GP8 <- Gear step (short) / Chord >=2.5s BLE pair
PIN_VBAT_ADC = None    # Optional: external stable 12V DC assumed, no battery ADC required

RTC_I2C_ID = 0
RTC_I2C_ADDR = 0x68

# --- Fixed Onboard Pins on Waveshare RP2040-BLE ---
PIN_BLE_STATE = 15     # GP15 <- WS-B01 connection status (1 = connected)
PIN_RGB_ONBOARD = 16   # GP16 -> Onboard WS2812B RGB LED
PIN_BLE_TX = 20        # GP20 -> UART1 TX (WS-B01 RX)
PIN_BLE_RX = 21        # GP21 <- UART1 RX (WS-B01 TX)
PIN_BLE_UART_ID = 1    # UART1 connects RP2040 (GP20/GP21) to onboard WS-B01 BLE
PIN_VBUS_SENSE = 29    # GP29 / ADC3 -> Onboard VBUS/2 voltage divider on RP2040-BLE

BLE_BAUD_RATE = 115200
PWM_FREQ_HZ = 25000

# --- Button Timings (ms) ---
BTN_DEBOUNCE_MS = 30
BTN_POWER_LONG_MS = 3000
BTN_PAIR_LONG_MS = 2500
BTN_CHORD_WINDOW_MS = 300

# --- Wind Modes & Differentiated Gear Counts ---
MODE_CONSTANT = 0
MODE_OSCILLATION = 1
MODE_SCENE = 2
MODE_CUSTOM = 3

MODE_MAX_GEARS = {
    MODE_CONSTANT: 5,
    MODE_OSCILLATION: 4,
    MODE_SCENE: 4,
    MODE_CUSTOM: 3,
}

# --- Reusable Fan Hardware Profiles ---
FAN_PRESETS = {
    "noctua_a12x25_g2": {
        "preset": "noctua_a12x25_g2",
        "minPwm": 20,      # Datasheet: 1-19% undefined; 20-100% linear (360-1800 RPM)
        "maxPwm": 100,
        "zeroStop": "pwm0",  # Datasheet: 0% duty = stop (MOSFET cuts standby on power-off)
        "kickPct": 35,
        "kickMs": 250,
        "ppr": 2,
        "freq": 25000,
        "pwmInvert": False,
        "rpmCurve": [[20, 360], [40, 750], [60, 1100], [80, 1450], [100, 1800]],
    },
    "generic_120_pwm": {
        "preset": "generic_120_pwm",
        "minPwm": 25,
        "maxPwm": 100,
        "zeroStop": "mosfet",  # Cuts 12V high-side MOSFET when logical speed == 0%
        "kickPct": 40,
        "kickMs": 300,
        "ppr": 2,
        "freq": 25000,
        "pwmInvert": False,
        "rpmCurve": [],
    },
}


def make_default_state():
    """Return initial device configuration dictionary."""
    # TODO: Finalize default presets, curves, and LED mappings during Phase 2 implementation.
    return {
        "on": True,
        "m": MODE_CONSTANT,
        "gears": {"0": 2, "1": 2, "2": 1, "3": 1},
        "fan": dict(FAN_PRESETS["noctua_a12x25_g2"]),
        "led": {"en": True, "bri": 80, "fx": "solid", "ovr": False, "col": "#00B4FF"},
        "timer": {
            "offMin": 0,
            "wakeMode": "none",  # "none" | "countdown" | "clock"
            "wakeMin": 0,
            "wakeAt": "07:30",
            "repeat": False,
            "standbyBle": True,  # Default ON during standby; configurable from Web UI
        },
        "name": "SmartFan-BLE",
    }

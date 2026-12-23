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
NEOPIXEL_RGB_ORDER = (0, 1, 2, 3)  # Waveshare RP2040-BLE GP16 LED uses RGB wire order (not GRB)
PIN_BLE_TX = 20        # GP20 -> UART1 TX (WS-B01 RX)
PIN_BLE_RX = 21        # GP21 <- UART1 RX (WS-B01 TX)
PIN_BLE_UART_ID = 1    # UART1 connects RP2040 (GP20/GP21) to onboard WS-B01 BLE
PIN_VBUS_SENSE = 29    # GP29 / ADC3 -> Onboard VBUS/2 voltage divider on RP2040-BLE

BLE_BAUD_RATE = 115200
PWM_FREQ_HZ = 25000
DEFAULT_BLE_NAME = "SmartFan"

# --- Button Timings (ms) ---
BTN_DEBOUNCE_MS = 30
BTN_POWER_LONG_MS = 3000
BTN_PAIR_LONG_MS = 2500
BTN_CHORD_WINDOW_MS = 300

# --- Wind Modes & Unified 4-Gear Coefficients ---
MODE_CONSTANT = 0      # 匀速
MODE_OSCILLATION = 1   # 摇头
MODE_NATURAL = 2       # 自然
MODE_CUSTOM = 3        # 自定义

GEAR_COEFFS = (0.25, 0.50, 0.75, 1.00)
MODE_RGB_WEIGHTS = (
    (0.0, 0.0, 1.0),  # 0 匀速: 只亮蓝
    (1.0, 1.0, 0.0),  # 1 摇头: 红+绿 (黄)
    (0.0, 1.0, 0.0),  # 2 自然: 只亮绿
    (1.0, 0.0, 1.0),  # 3 自定义: 红+蓝 (紫)
)
MODE_HUES_DEG = (240, 60, 120, 300)

MAX_SCHEDULES = 8
MAX_CURVE_POINTS = 10
MAX_COUNTDOWN_SEC = 23 * 3600 + 59 * 60  # 23h59m = 86340s
PAIRING_DURATION_MS = 60000
LED_SLEEP_HOLD_MS = 10000
LED_SLEEP_FADE_MS = 500
LED_CONNECTED_FLASH_MS = 800
LED_FAST_BLINK_HALF_MS = 125
LED_BREATH_PERIOD_MS = 2400

MODE_MAX_GEARS = {
    MODE_CONSTANT: 4,
    MODE_OSCILLATION: 4,
    MODE_NATURAL: 4,
    MODE_CUSTOM: 4,
}

# --- Reusable Fan Hardware Profiles ---
FAN_PRESETS = {
    "noctua_a12x25_g2": {
        "preset": "noctua_a12x25_g2",
        "minPwm": 20,      # Datasheet: 1-19% undefined; 20-100% linear (360-1800 RPM)
        "maxPwm": 100,
        "stopCut": False,  # False -> 0% PWM stop; True -> cut 12V MOSFET when logical == 0%
        "kickPct": 35,
        "kickMs": 250,
        "ppr": 2,
        "freq": 25000,
        "pwmInvert": False,
        "maxRpm": 1800,
        "rpmCurve": [[20, 360], [40, 750], [60, 1100], [80, 1450], [100, 1800]],
    },
    "generic_120_pwm": {
        "preset": "generic_120_pwm",
        "minPwm": 25,
        "maxPwm": 100,
        "stopCut": True,
        "kickPct": 40,
        "kickMs": 300,
        "ppr": 2,
        "freq": 25000,
        "pwmInvert": False,
        "maxRpm": 1800,
        "rpmCurve": [],
    },
}


def make_default_state():
    """Return initial device configuration dictionary aligned with the finalized spec."""
    fan = dict(FAN_PRESETS["noctua_a12x25_g2"])
    fan["rpmCurve"] = [list(pt) for pt in fan["rpmCurve"]]
    return {
        "on": False,                     # Cold boot always defaults to OFF / Standby
        "m": MODE_CONSTANT,              # 0: 匀速, 1: 摇头, 2: 自然, 3: 自定义
        "gears": [1, 1, 1, 1],           # 1-indexed gear/slot per mode (1..4), factory default Gear 1
        "stepless": [False, False, False],  # Stepless override flags for modes 0..2
        "speeds": [25, 25, 25],          # Stepless percent (1..100) for modes 0..2
        "oscPer": 6,                     # Oscillation period in seconds (3..12)
        "ledMode": "always",             # "always" (常亮) | "sleep" (10s + 0.5s 渐灭)
        "curves": [None, None, None, None],  # 4 independent nullable custom curve slots
        "scheds": [],                    # Up to 8 persisted schedules (t=0 once, t=1 cycle)
        "standbyBle": True,              # Keep WS-B01 advertising during standby
        "fan": fan,
        "name": DEFAULT_BLE_NAME,
    }

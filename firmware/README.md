# 主控固件工程骨架 (`firmware/`)

已锁定技术栈：**Waveshare RP2040-BLE** + **MicroPython**。

## 核心控制管线

1. **逻辑风量归一化 (`modes.py`)**：4 大模式（匀速风 5 档、模拟摇头 4 档、模拟场景 4 档、自定义曲线 3 槽位）统一输出 **`0.0% ~ 100.0%`** 逻辑风量，与具体风扇硬件解耦。
2. **多风扇适配档案与映射 (`config.py` & `fan_driver.py`)**：依据 `FanProfile`（默认内置 `Noctua NF-A12x25 G2 PWM`：`minPwm=20%`, `maxPwm=100%`, `zeroStop="pwm0"`, `ppr=2`）将逻辑风量映射到有效 PWM 区间，并结合 `GP4` 高边 12V MOSFET 保证不同风扇在 `0%` 或关机时均可彻底停转。
3. **TACH 一键自动标定与堵转保护 (`calibration.py` & `fan_driver.py`)**：利用第 3 脚 `TACH` 脉冲测量真实 `RPM`，支持网页触发自动探测 `0%` 停转能力、最小起转占空比 `minPwm` 与实测转速曲线，并在运行中检测风扇堵转。

## 目录结构

- `src/config.py`：RP2040-BLE 引脚定义、模式枚举、按键参数及 `FAN_PRESETS` 默认档案
- `src/main.py`：主控入口与 50 Hz 控制循环骨架（接入标定优先覆盖）
- `src/buttons.py`：双实体按键状态机骨架
- `src/modes.py`：4 大离线模式逻辑风量生成引擎骨架
- `src/fan_driver.py`：4 线风扇 PWM 映射、MOSFET 开关、TACH 测速与堵转检测骨架
- `src/calibration.py`：TACH 一键自动标定状态机骨架
- `src/rgb_led.py`：WS2812B（板载 `GP16` + 外接 `GP6`）状态指示灯骨架
- `src/ble_uart.py`：`UART1` (`GP20/GP21`) AT 指令配置及 JSON（含 `fan`/`cal` 指令）收发骨架
- `src/storage.py`：RP2040 Flash 配置持久化骨架
- `tests/`：宿主机逻辑单元测试目录

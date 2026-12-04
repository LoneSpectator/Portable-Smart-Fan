# 主控固件工程骨架 (`firmware/`)

已锁定技术栈：**Waveshare RP2040-BLE** + **MicroPython**。

## 核心控制管线

1. **逻辑风量归一化 (`modes.py`)**：4 大模式（匀速风 5 档、模拟摇头 4 档、模拟场景 4 档、自定义曲线 3 槽位）统一输出 **`0.0% ~ 100.0%`** 逻辑风量，与具体风扇硬件解耦。
2. **多风扇适配档案与映射 (`config.py` & `fan_driver.py`)**：依据 `FanProfile`（默认内置 `Noctua NF-A12x25 G2 PWM`：`minPwm=20%`, `maxPwm=100%`, `zeroStop="pwm0"`, `ppr=2`）将逻辑风量映射到有效 PWM 区间，并结合 `GP4` 高边 12V MOSFET 保证不同风扇在 `0%` 或关机时均可彻底停转。
3. **TACH 一键自动标定与堵转保护 (`calibration.py` & `fan_driver.py`)**：利用第 3 脚 `TACH` 脉冲测量真实 `RPM`，支持网页触发自动探测 `0%` 停转能力、最小起转占空比 `minPwm` 与实测转速曲线，并在运行中检测风扇堵转。
4. **双兼容 RTC 定时与待机唤醒 (`rtc_clock.py`)**：开机探测 `I2C0 (GP0/GP1)` 上是否连接 `DS3231/DS3232` (`CR1220`) 纽扣电池模块（`GP5` 为 `INT` 闹钟唤醒中断）；未连接时自动降级使用 RP2040 内置 `machine.RTC`。待机期间默认保持低功耗蓝牙广播（`standbyBle = True`），可通过手机网页关闭。

## 目录结构

- `src/config.py`：RP2040-BLE 引脚定义、模式枚举、`FAN_PRESETS` 及默认定时配置
- `src/main.py`：主控初始化、50 Hz 运行循环与浅休眠待机唤醒调度骨架
- `src/buttons.py`：双实体按键状态机骨架
- `src/modes.py`：4 大离线模式逻辑风量生成引擎骨架
- `src/fan_driver.py`：4 线风扇 PWM 映射、MOSFET 开关、TACH 测速与堵转检测骨架
- `src/calibration.py`：TACH 一键自动标定状态机骨架
- `src/rtc_clock.py`：外置 `DS3231/DS3232`（含温度读取与硬件闹钟）及内置 RTC 降级驱动骨架
- `src/rgb_led.py`：复用 `RP2040-BLE` 板载 `GP16 WS2812B` 状态指示灯骨架
- `src/ble_uart.py`：`UART1` (`GP20/GP21`) AT 指令配置（含待机广播策略）及 JSON 收发骨架
- `src/storage.py`：RP2040 Flash 配置持久化骨架
- `tests/`：宿主机逻辑单元测试目录

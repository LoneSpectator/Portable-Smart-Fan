# 主控固件 (`firmware/`)

已锁定技术栈：**Waveshare RP2040-BLE** + **MicroPython v1.29**。

## 核心控制特性

1. **冷启动默认待机**：因内部 UPS 板持续供电，冷上电/复位默认 **`on = False`**（`GP4 = 0`、`GP2 = 0%`、灯珠熄灭），同时恢复 Flash 记忆参数。
2. **4 大模式与统一 4 档系数 (`modes.py`)**：`匀速`、`摇头`、`自然` 共享 4 档系数 `{0.25, 0.50, 0.75, 1.00}`（支持手机 `1%~100%` 无级调节）；`自定义` 提供 4 个默认为空的独立曲线槽位（全部为空时实体按键自动跳过该模式）。
3. **双实体按键状态机 (`buttons.py`)**：`SW1` 长按 `3s` 立即开关机（带松手防误触）、短按切模式；`SW2` 短按切档位/非空槽位；`SW1 + SW2` 在 300 ms 内同时按下并连续保持 `2.5s` 进入 `60s` 蓝牙配对广播（蓝色 `4 Hz` 快闪）。
4. **倒计时与定时 (`scheduler.py`)**：支持 `<=23h59m` 倒计时与最多 8 条持久化定时（`单次` / `循环`，支持跨午夜及 `周一~周日` 位掩码）。倒计时按收到命令后的实际经过时间计算。循环计划按最近两次有效采样的阶段变化执行，阶段内保留手动操作。
5. **多风扇适配与自动标定 (`fan_driver.py` / `calibration.py`)**：`25 kHz` PWM 线性映射 `[minPwm, maxPwm]`、`停转断电` 切换（`0% PWM` 或切断 `12V` MOSFET）、`TACH` 堵转检测及 10 步一键自动标定。关机立即取消标定。GP3 依靠外部上拉电阻 R5 测速，使用前请确认已焊接。
6. **板载 RGB 指示灯 (`rgb_led.py`)**：`GP16 WS2812B` 纯通道组合定色（`匀速`=蓝、`摇头`=红绿/黄、`自然`=绿、`自定义`=红蓝/紫），以感知亮度区分档位/无级风量（1~4 档峰值 `16/44/93/160`）；支持 **`常亮`** / **`睡眠`（10s 后 0.5s 渐灭）**、蓝牙配对蓝色 `4 Hz` 快闪（连接成功纯绿 `0.8s`）、风扇自动标定纯红 `2.4s` 呼吸灯与风扇异常/堵转红色 `4 Hz` 快闪。
7. **WS-B01 蓝牙与 DS323x RTC (`ble_uart.py` / `rtc_clock.py`)**：默认广播名 **`SmartFan`**，带 `ER+7` 防护与断开后改名机制；开机探测 `I2C0 0x68`。外置时钟读写异常、停振或日历无效时暂停单次和循环定时，倒计时继续。启动时等待 50 ms，再探测 0x68。每次校时都重新探测。仅当本次上电从未收到应答且本次明确为地址 NACK 时，使用内置时钟。总线超时或已识别的外置时钟掉线会报告失败。网页会自动校时，也可在定时页重试。

## 目录结构

- `src/config.py`：引脚定义、模式与颜色常量、`FAN_PRESETS` 及默认配置
- `src/storage.py`：LittleFS 原子写入与配置校验迁移 (`fan_state.json`)
- `src/buttons.py`：双按键消抖、3s 长按开关机与 2.5s 双键配对状态机
- `src/modes.py`：4 模式逻辑风量计算引擎（含 4 谐波自然风与曲线插值）
- `src/scheduler.py`：倒计时、`单次`/`循环` 定时与最近操作 (`nxt`) 计算
- `src/fan_driver.py`：25 kHz PWM 映射、MOSFET `stopCut` 控制、TACH 测速与堵转检测
- `src/calibration.py`：10 步非阻塞风扇自动标定状态机
- `src/rtc_clock.py`：`DS3231M/DS3231/DS3232` I2C 与内置 `RTC` 双兼容驱动
- `src/rgb_led.py`：纯通道 WS2812B 指示灯、感知亮度档位映射、`睡眠` 渐灭与快闪覆盖
- `src/ble_uart.py`：`UART1` AT 管理与 `0xFFF0` JSON 协议分发器
- `src/hw_diag.py`：独立硬件自检模块
- `src/main.py`：主控初始化、50 Hz 运行 / 20 Hz 待机主循环
- `tools/deploy_fw.py`：零依赖一键部署并冒烟验证全量固件 CLI
- `tools/hw_check.py`：零依赖一键硬件自检 CLI
- `tests/`：宿主机单元测试，覆盖控制、校时、定时和硬件诊断

## 断电走时检查

先关闭手机网页，运行 `python3 tools/hw_check.py --no-rtc-init --no-fan` 检查 RTC。该选项只读外置时钟，保留断电后的时间和 OSF。正常诊断也不会用占位日期清除 OSF。主循环按秒检查计划，GP5 预留，当前未启用硬件闹钟唤醒。

## 常用命令

```bash
# 运行宿主机单元测试
python3 -m unittest discover -s firmware/tests -p 'test_*.py' -v

# 一键部署全量固件到 RP2040-BLE（自动冒烟验证并软复位运行 /main.py）
python3 firmware/tools/deploy_fw.py

# 硬件快速自检（跳过风扇 PWM/TACH 扫速）
python3 firmware/tools/hw_check.py --no-fan
```

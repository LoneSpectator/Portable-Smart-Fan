# Portable Smart Fan (基于 Waveshare RP2040-BLE 的通用 4 线便携智能风扇)

基于 **Waveshare RP2040-BLE（MicroPython）** 与标准 **12cm 4-Pin PWM 电脑风扇**（默认参考风扇：**Noctua NF-A12x25 G2 PWM chromax.black**）打造的通用便携智能风扇工程。支持蓝牙连接手机网页详细调参、**外置 `DS3231/DS3232` 纽扣电池 RTC 定时唤醒**，并内置**风扇适配档案 (`FanProfile`) + TACH 一键自动标定**，方便更换其他品牌 12cm 4 线风扇后无痛复用。

> 当前仓库已完成**按最终确认需求对齐后的完整工程骨架与技术规范**，可待审阅确认后分阶段进入各模块具体编码实现。

---

## 仓库目录结构

```text
Portable-Smart-Fan/
├── LICENSE
├── README.md
├── .gitignore
├── docs/                           # 架构边界、蓝牙通信协议、模式与按键规范
│   ├── architecture.md             # 外部 12V 供电边界、Noctua G2 规格、RTC 与多风扇复用设计
│   ├── protocol.md                 # BLE 0xFFF0 透传串口 JSON 协议 (含 fan / cal / time / timer)
│   └── modes-and-ui.md             # 逻辑风量映射、4 模式差异化档位、双按键与待机唤醒流程
├── firmware/                       # 主控固件工程骨架 (Waveshare RP2040-BLE + MicroPython)
│   ├── README.md
│   ├── src/
│   │   ├── config.py               # 引脚映射、模式枚举、FAN_PRESETS 及默认定时配置
│   │   ├── main.py                 # 主控初始化、50 Hz 循环与浅休眠定时唤醒骨架
│   │   ├── buttons.py              # 双实体按键（3s+ 开关机 / 短按 / 双键配对）骨架
│   │   ├── modes.py                # 4 大离线模式归一化逻辑风量计算引擎骨架
│   │   ├── fan_driver.py           # 4 线 25kHz PWM 映射、12V MOSFET 开关、TACH 测速与堵转检测
│   │   ├── calibration.py          # TACH 一键自动标定状态机骨架
│   │   ├── rtc_clock.py            # 可选 DS3231/DS3232 纽扣电池 RTC 及内置 RTC 降级骨架
│   │   ├── rgb_led.py              # 单颗高亮 WS2812B（及板载灯）驱动与状态反馈骨架
│   │   ├── ble_uart.py             # WS-B01 UART1 AT 指令（含待机广播策略）与 JSON 收发骨架
│   │   └── storage.py              # RP2040 Flash 掉电记忆持久化骨架
│   └── tests/                      # 宿主机单元测试目录
├── web/                            # 手机端 Web Bluetooth 设置网页骨架 (React + TS + Vite)
│   ├── README.md
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   ├── index.html
│   └── src/
│       ├── App.tsx
│       ├── main.tsx
│       ├── types/                  # BLE API 声明、FanProfile / Calibration / Timer / State 模型
│       ├── services/bleClient.ts   # BLE 0xFFF0 连接与 20B 分包发送队列骨架
│       └── components/             # 连接遥测、模式档位、曲线、RGB、RTC 定时、风扇标定面板占位
├── enclosure/                      # 外壳 3D 设计目录 (由用户自行建模)
│   ├── README.md                   # Noctua NF-A12x25 G2、RP2040-BLE 与 CR1220 RTC 机械参考尺寸
│   ├── cad/                        # 存放 CAD 源文件
│   └── print/                      # 存放可打印 .stl / .3mf 文件
└── hardware/                       # 硬件接线与器件选型 (当前洞洞板验证，后续再做 PCB)
    ├── README.md
    ├── wiring-and-bom.md           # 12V→5V(VSYS) 供电、PWM 缓冲、TACH 上拉与 RTC 5线接法及 BOM
    └── pcb/                        # 预留未来正式版 KiCad PCB 工程与打样文件
```

---

## 已确认的核心设计要点

1. **主控供电与硬件边界**：
   - 主控采用 **Waveshare RP2040-BLE** + **MicroPython**；外部提供稳定 **`+12V DC`**，经 `12V → 5.0V` 降压接入核心板 `VSYS (Pin 23)`（由板载 `RT9013-33` 稳压至 `3.3V`，最大耐压 `5.5V`），同时满足风扇 `5V` PWM 上拉和高亮 `WS2812B` 供电。
2. **标准 4 线 PWM + 多风扇可复用架构**：
   - 完整接入 `1:GND / 2:+12V / 3:TACH / 4:PWM`：硬件保留 **`>= 2A` 高边 12V P-MOSFET 开关 (`GP4`)** + **`5V` 开漏 `25 kHz` PWM 缓冲 (`GP2`)** + **`2.2 kΩ → 3.3V` TACH 上拉 (`GP3`)**。
   - 默认内置 **Noctua NF-A12x25 G2 PWM** 参数档案（`0%` 停转、`1–19%` 死区跳过、`20–100%` 线性 `360–1800 RPM`），同时支持网页触发 **TACH 一键自动标定** 适配任意其他 12cm 4 线风扇，并实时监测 RPM 与堵转告警。
3. **可选 `DS3231 / DS3232 (CR1220)` 纽扣电池 RTC + 定时唤醒**：
   - 开机自动探测 `I2C0 (GP0/GP1)` 地址 `0x68`：接上 `DS3231/DS3232` 模块（`VCC` 接 **`3V3`**、`INT` 接 `GP5`）即可断电长期走时、采集环境温度并支持硬件闹钟精准唤醒；未接时自动降级为 RP2040 内置 RTC。
   - 待机等待唤醒期间**默认开启低功耗蓝牙广播**（`standbyBle = true`，手机随时可连接唤醒），可在手机网页中自由修改关闭。
4. **离线 4 模式与锁定交互**：
   - **4 大模式**：匀速风（5 档）、模拟摇头（4 档）、模拟场景（4 种自然风）、自定义曲线（3 个机载槽位）。
   - **双实体按键**：开关模式键（长按 `3s+` 开关机 / 短按切模式）、档位键（短按切档）、两键同按进入蓝牙配对；配合 **单颗高亮全彩 RGB LED** 指示。

---

## 推进路线

- [x] **阶段 0**：完成仓库骨架搭建与需求逐项确认对齐
- [ ] **阶段 1（待你确认骨架后开始）**：实现 **MicroPython 主控固件**（含 `FanProfile` 映射、`FanCalibrator`、`RtcClock` 定时唤醒、双按键防误触、4 模式算法与宿主机单元测试）
- [ ] **阶段 2**：实现 **手机端 Web Bluetooth 控制台**（含实时 RPM 仪表、SVG 曲线编辑器、RGB 调色、RTC 定时面板、风扇标定向导与离线虚拟风扇仿真模式）
- [ ] **阶段 3**：按需求补充正式版载板 KiCad 原理图与 PCB 生产文件（当前可先按 [接线与 BOM 清单](hardware/wiring-and-bom.md) 进行洞洞板验证）

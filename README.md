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
│   │   ├── rgb_led.py              # 复用板载 GP16 WS2812B 状态指示灯驱动骨架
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
│   ├── README.md                   # 风扇、RP2040-BLE、RTC 与 80×25mm 窄条载板精准机械坐标参考
│   ├── cad/                        # 存放 CAD 源文件
│   └── print/                      # 存放可打印 .stl / .3mf 文件
└── hardware/                       # 邮票孔窄条双面载板设计及器件选型 (后续生成 KiCad PCB)
    ├── README.md
    ├── carrier-board-spec.md       # 80×25mm 载板电路规格、J_MOD 贴片排母与 BOM (0805/SOT-23/SOP-8)
    └── pcb/                        # 预留 KiCad 8 原理图、PCB 与嘉立创打样文件
```

---

## 已确认的核心设计要点

1. **主控供电与窄条双面载板架构 (`80.0 × 25.0 mm`)**：
   - 载板受限于 12025 风扇侧边宽度（最宽 `25 mm`），首选**两端短边（各留 `1.5 mm` 净空）卡槽安装**，并在四角预留 `4 × M2` 备用安装孔（`68.5 × 20.0 mm`）。
   - **背面 (`B.Cu`，朝向外壳)**：邮票孔手焊 **Waveshare RP2040-BLE** 与 2 颗 **Omron B3F-1060** 直插微动开关，与核心板自带 **`GP16 WS2812B`** 严格共线于 `Y = 8.5 mm`（省去外接 LED 与 `GP6`），并在开关与核心板 `FPC` 间预留 `9.8 mm` 全平净空。
   - **正面 (`F.Cu`，朝向机身内部)**：单面集中贴装 `17` 颗低矮基础器件及顶边 `1` 条 **`J_MOD (1×14P 2.54 mm)`** 贴片排母；右侧 `Pin 11..14` 竖插绿色 `12V→5V` 降压板（需先割断 `ADJ` 并短接 `5V`，板内已将 `EN` 直连 `IN+`），经 **`D1 (SS34)` 防倒灌肖特基二极管** 供电至 `VSYS (Pin 23)`；最右侧通孔手焊 `J1 (2P 90°)` 12V 输入弯针与 `J3 (4P 90°)` 风扇弯座。
2. **标准 4 线 PWM + 多风扇可复用架构**：
   - 完整接入 `1:GND / 2:+12V / 3:TACH / 4:PWM`：硬件保留 **`AO4407A` 高边 `12V` P-MOSFET 开关 (`GP4`, 含 `10kΩ/10kΩ` 安全栅压分压)** + **`SN74LVC1G07` `5V` 开漏 `25 kHz` PWM 缓冲 (`GP2`)** + **`2.2 kΩ → 3.3V` TACH 上拉 (`GP3`)**。
   - 默认内置 **Noctua NF-A12x25 G2 PWM** 参数档案（`0%` 停转、`1–19%` 死区跳过、`20–100%` 线性 `360–1800 RPM`），同时支持网页触发 **TACH 一键自动标定** 适配任意其他 12cm 4 线风扇，并实时监测 RPM 与堵转告警。
3. **可选 `DS3232 (CR1220)` 纽扣电池 RTC + 定时唤醒**：
   - 通过载板正面 `J_MOD Pin 1..7` 直插 `DS3232 CR1220` 模块（电池面朝上方便更换，`VCC→3V3`、`INT→GP5`，中间与降压板隔开 3 针空位），开机自动探测 `I2C0 (0x68)`：接上即可断电长期走时、采集环境温度并支持硬件闹钟精准唤醒；未接时自动降级为 RP2040 内置 RTC。
   - 待机等待唤醒期间**默认开启低功耗蓝牙广播**（`standbyBle = true`，手机随时可连接唤醒），可在手机网页中自由修改关闭。
4. **离线 4 模式与锁定交互**：
   - **4 大模式**：匀速风（5 档）、模拟摇头（4 档）、模拟场景（4 种自然风）、自定义曲线（3 个机载槽位）。
   - **双实体按键**：开关模式键（长按 `3s+` 开关机 / 短按切模式）、档位键（短按切档）、两键同按进入蓝牙配对；配合 **核心板背面自带 `GP16` 全彩 RGB LED 朝外壳指示**。

---

## 推进路线

- [x] **阶段 0**：完成仓库骨架搭建、硬件/RTC/简易载板选型与精确机械坐标对齐
- [ ] **阶段 1**：输出正式版载板 KiCad 8 原理图/PCB 与嘉立创打样文件（详见 [载板规格与 BOM](hardware/carrier-board-spec.md)），并实现 **MicroPython 主控固件**
- [ ] **阶段 2**：实现 **手机端 Web Bluetooth 控制台**（含实时 RPM 仪表、SVG 曲线编辑器、RGB 调色、RTC 定时面板、风扇标定向导与离线虚拟风扇仿真模式）

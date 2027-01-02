# Portable Smart Fan (基于 Waveshare RP2040-BLE 的通用 4 线便携智能风扇)

基于 **Waveshare RP2040-BLE（MicroPython）** 与标准 **12cm 4-Pin PWM 电脑风扇**（默认参考风扇：**Noctua NF-A12x25 G2 PWM chromax.black**）打造的通用便携智能风扇工程。支持蓝牙连接手机网页详细调参、**外置 `DS3231/DS3232` 纽扣电池 RTC 定时唤醒**，并内置**风扇适配档案 (`FanProfile`) + TACH 一键自动标定**，方便更换其他品牌 12cm 4 线风扇后无痛复用。

> [V3 底板](hardware/v3/README.md) 为 100 × 25 mm，集成降压与 DS3231M，可下载嘉立创 EDA 工程、贴装清单和外壳定位图。首板待实测。已有 80 × 25 mm 底板请查阅 [V2 资料](hardware/README.md)，两版的 J3 针序相对板边相反。
>
> 主控和网页的使用方法见[模式与交互](docs/modes-and-ui.md)和[蓝牙协议](docs/protocol.md)。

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
└── hardware/                       # 邮票孔窄条双面载板设计、器件选型与立创 EDA 专业版工程
    ├── README.md
    ├── v3/                         # 100×25 mm 集成降压与 RTC，嘉立创 EDA 本地工程及贴装清单
    ├── carrier-board-spec.md       # 80×25mm 载板电路规格、J_MOD 贴片排母与审计加固 BOM
    └── pcb/                        # 立创 EDA 专业版归档 (.epro2) 与可复现生成脚本
        ├── Portable-Smart-Fan-Carrier.epro2
        └── generate_epro2.py
```

---

## V2 硬件与通用控制功能

1. **主控供电与窄条双面载板架构 (`80.0 × 25.0 mm`)**：
   - 载板受限于 12025 风扇侧边宽度（最宽 `25 mm`），首选**两端短边（各留 `1.5 mm` 净空）卡槽安装**，另预留 **3 点 `M2` 备用安装孔**（左侧 `(3.0, 2.5)/(3.0, 22.5)` + 右侧天线与弯座间 `(72.0, 15.5)` 尼龙 M2 孔）。
   - **背面 (`B.Cu`，朝向外壳)**：邮票孔手焊 **Waveshare RP2040-BLE** 与 `2` 颗 **Omron B3F-1060** 直插微动开关，与核心板自带 **`GP16 WS2812B`** 共线于 **`Y = 7.8 mm`**（省去外接 LED 与 `GP6`），并在开关与核心板 `FPC` 间预留 `9.95 mm` 全平净空。
   - **正面 (`F.Cu`，朝向机身内部)**：单面集中贴装 `34` 颗已绑定立创商城官方库的 `BOM=yes` SMT 器件（含 `33` 颗常规贴片件及 `1` 条 **`J_MOD (22710114CNG1MUT04 / C41431921, 7.1 mm)`** 贴片立式排母）并预留 `R4 (DNP)` 焊盘；`Pin 14..11` **平叠直插**绿色 `12V→5V` 降压板（芯片/电感面朝下焊直排针、`5V/ADJ` 跳线面朝上、沿板宽 `20.1 mm` 方向排布；插前先割断 `ADJ` 并短接 `5V`，板内通过 **`150kΩ / 100kΩ`** 限流分压使能 `EN`），经 **`F1 (2.6A PTC)`** + **`AO4407A` 防反接 (`Q_RPP + Z1`)** + **`D1 (SS34)`** 供电至 `VSYS (Pin 23)`；`X_back = 76.5 mm` 处通孔手焊防呆 **`J1 (CJT A2543WR-2P-2, Ø1.20 mm 孔, 1:GND@20.00 / 2:+12V@22.54)`** 与 **`J3 (CJT A2543WR-4P-2, Ø1.20 mm 孔)`**（Type 2 顶置护墙 `+Z`、外伸 `+X_back`，`J3` 已按 Noctua `A2543HC-4P` 三维核验对齐 **`1:GND @ 3.50 .. 4:PWM @ 11.12`**，须切平 `Pin 4` 约 `2.5 mm` 护墙避让导筋并做断电通断复核）。
2. **标准 4 线 PWM + 多风扇可复用架构**：
   - 完整接入 `1:GND / 2:+12V / 3:TACH / 4:PWM`：硬件保留 **`AO4407A` 高边开关 (`GP4`, `10kΩ/10kΩ` + `47nF C_gs` 软启动)** + **`SN74LVC1G07` 3V3 供电的 `25 kHz` 开漏 PWM 缓冲 (`GP2`, `22Ω` 串阻 + `R4=DNP`)** + **`2.2 kΩ → 3V3` 上拉及 `4.7kΩ/10nF` RC 低通 TACH 采样 (`GP3`)**。
   - 默认内置 **Noctua NF-A12x25 G2 PWM** 参数档案（`0%` 停转、`1–19%` 死区跳过、`20–100%` 线性 `360–1800 RPM`），同时支持网页触发 **TACH 一键自动标定** 适配任意其他 12cm 4 线风扇，并实时监测 RPM 与堵转告警。
3. **可选 `DS3232 (CR1220)` 纽扣电池 RTC + 定时唤醒**：
   - 通过载板正面 `J_MOD Pin 1..7` 平叠直插 `DS3232 CR1220` 模块（直排针焊在芯片面朝下垂直插入排母、`CR1220` 电池座面朝上方便更换，`VCC→3V3`、`SDA/SCL/INT` 板载 `10kΩ→3V3` 与模块上拉并联等效 `~5kΩ`，中间与降压板隔开 3 针空位），开机自动探测 `I2C0 (0x68)`：断电后由电池维持走时。主循环按秒检查定时，GP5 预留。未接时使用 RP2040 内置 RTC，冷启动后需重新校时。
   - 待机等待唤醒期间**默认开启低功耗蓝牙广播**（`standbyBle = true`，手机随时可连接唤醒），可在手机网页中自由修改关闭。
4. **离线 4 模式与锁定交互 (`SmartFan`)**：
   - **4 大模式**：`匀速`（Web 谷歌蓝 / 硬件纯蓝，4 档）、`摇头`（Web 琥珀金 / 硬件红绿黄，4 档）、`自然`（Web 深翡翠绿 / 硬件纯绿，4 档）、`自定义`（Web 幻紫 / 硬件红蓝紫，4 个默认为空的独立曲线槽位）。
   - **双实体按键**：`SW1`（长按 `3s` 立即开关机 / 短按切模式，槽位全空跳过自定义）、`SW2`（短按切档/非空槽位）、两键同按 `2.5s` 进入蓝牙配对（蓝色 `4 Hz` 快闪）；配合板载 **`GP16 WS2812B`**（纯通道定色、感知亮度指示档位，支持 `常亮` / `睡眠 10s+0.5s 渐灭`，风扇自动标定纯红呼吸灯，风扇异常/堵转红色 `4 Hz` 快闪）。
   - **控制端部署**：支持直接通过 `docker-compose.yml` 执行 `docker compose up -d` 拉取 GHCR 多架构镜像一键部署（默认 `:8080` HTTP 与 `:8443` 自动自签 HTTPS 直连启用 Web Bluetooth）。

---

## 推进路线

- [x] **阶段 0**：完成仓库骨架搭建、硬件/RTC/载板方案确定及精准机械坐标对齐
- [x] **阶段 1a**：输出审计加固版立创 EDA 专业版 `.epro2` 载板工程（详见 [`hardware/pcb/Portable-Smart-Fan-Carrier-v2.epro2`](hardware/pcb/Portable-Smart-Fan-Carrier-v2.epro2) 与 [载板规格与 BOM](hardware/carrier-board-spec.md)）
- [x] **阶段 1b**：完成实机硬件焊接自检与 **MicroPython 全量主控固件**（已部署至 `RP2040-BLE`，默认广播名 `SmartFan`）
- [x] **阶段 2**：完成 **Web Bluetooth 控制台 (`SmartFan`)**、单元测试与 **Docker 一键部署 / GHCR 多架构 CI**

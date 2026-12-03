# BLE 透传串口通信协议草案 (`SmartFan-BLE`)

## 1. 蓝牙传输通道

- **模组**：Waveshare RP2040-BLE 板载 `WS-B01`（蓝牙 5.1 双模串口模组）
- **GATT 服务 UUID**：`0xFFF0` (`0000fff0-0000-1000-8000-00805f9b34fb`)
- **特征值**：
  - `0xFFF1`（Notify）：MCU → 手机网页状态、曲线、标定、定时与遥测回传
  - `0xFFF2`（Write / Write Without Response）：手机网页 → MCU 下发参数
- **数据帧格式**：以换行符 `\n` (`0x0A`) 结尾的紧凑 UTF-8 JSON 字符串。
- **分包与兼容处理**：手机端按 `<= 20 Bytes` 切片串行写入以兼容最小 BLE MTU (23B)；主控端自动过滤 `WS-B01` 可能产生的 `ER+7` / `OK` / `TM+` AT 状态行。

---

## 2. 指令清单（草案）

### 手机端 → 主控 (`cmd`)

| 指令 | 示例载荷 | 说明 |
| --- | --- | --- |
| `sync` | `{"cmd":"sync"}` | 请求同步完整设备状态、RTC 状态、当前风扇档案及 3 个自定义曲线槽位 |
| `pwr` | `{"cmd":"pwr","on":true}` | 远程开关机 |
| `mode` | `{"cmd":"mode","m":0..3,"g":1..5}` | 切换模式 `m` 与模式内档位 `g` |
| `const` | `{"cmd":"const","spd":55,"gears":[20,40,60,80,100]}` | 匀速风逻辑风量微调或重设离线 5 档预设 |
| `osc` | `{"cmd":"osc","min":20,"max":75,"per":6.0,"wave":"sine"}` | 设置模拟摇头最小/最大逻辑风量、周期与波形 |
| `scene` | `{"cmd":"scene","id":1..4,"int":100,"turb":50,"sleepMin":30}` | 设置模拟场景编号、风力强度、阵风湍流与睡眠衰减 |
| `curve` | `{"cmd":"curve","slot":1..3,"name":"阶梯风","per":15,"smooth":true,"pts":[[0,30],[50,85],[100,30]]}` | 写入自定义风速曲线到机载槽位（最多 10 点） |
| `led` | `{"cmd":"led","en":true,"bri":80,"fx":"solid","ovr":false,"col":"#00B4FF","mcols":[...]}` | 设置高亮 RGB 指示灯开关、亮度、灯效与分模式/全局颜色 |
| `fan` | `{"cmd":"fan","preset":"noctua_g2","minPwm":20,"maxPwm":100,"zeroStop":"pwm0","kickPct":35,"kickMs":250,"ppr":2,"freq":25000}` | 切换预设风扇档案或手动微调硬件映射参数 |
| `cal` | `{"cmd":"cal","action":"start"}` | 启动或取消 (`"cancel"`) TACH 一键自动标定流程 |
| `time` | `{"cmd":"time","dt":[2026,12,3,4,18,20,0]}` | 自动校时（`[年,月,日,星期,时,分,秒]`），同步写入 `DS3231/DS3232` 与内置 RTC |
| `timer` | `{"cmd":"timer","offMin":0,"wakeMode":"clock","wakeMin":0,"wakeAt":"07:30","repeat":false,"standbyBle":true}` | 设置倒计时关机、定时唤醒模式（倒计时/钟表时刻）、是否每天重复及待机蓝牙广播开关 |
| `sys` | `{"cmd":"sys","name":"SmartFan-BLE","reset":false}` | 修改蓝牙广播名或恢复出厂设置 |

### 主控 → 手机端 (`t`)

| 帧类型 | 示例 / 说明 |
| --- | --- |
| `state` | 全量配置快照（`on`、`m`、`g`、各模式参数、`led`、`fan`、`timer`（含 `standbyBle`）、`rtc`（`ext`/`synced`/`temp`）、`name`） |
| `curve` | 单个曲线槽位 (`slot 1..3`) 定义，开机同步或写入时逐条下发 |
| `cal` | 标定实时进度/结果：`{"t":"cal","state":"running\|done\|cancelled\|err","step":3,"total":10,"pwm":30,"rpm":540}`；完成时附带探测到的 `zeroStop`、`minPwm`、`maxRpm` 与 `rpmCurve` (`[[pwm,rpm],...]`) |
| `tele` | 周期遥测（约 `2 Hz`）：`{"t":"tele","on":1,"m":0,"g":2,"out":40.0,"pwm":52.0,"rpm":960,"stall":0,"pair":0,"offRem":1800,"temp":25.5}`（含逻辑风量 `out`、硬件 `pwm`、实测 `rpm`、堵转告警 `stall`、关机倒计时剩余秒数 `offRem` 及 RTC 环境温度 `temp`） |
| `ack` / `err` | 指令确认或参数校验错误提示 |

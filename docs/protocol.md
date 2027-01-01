# BLE 透传串口通信协议 (`SmartFan`)

## 1. 蓝牙传输通道

- **模组**：Waveshare RP2040-BLE 板载 `WS-B01`（`KT6368A`，蓝牙 5.1 双模串口模组，`115200 bps`）
- **GATT 服务 UUID**：`0xFFF0` (`0000fff0-0000-1000-8000-00805f9b34fb`)
- **默认特征值**（[微雪 RP2040-BLE 用户手册 V1.1，第 10–11 页](https://www.waveshare.net/w/upload/4/4a/RP2040-BLE_%E7%94%A8%E6%88%B7%E6%89%8B%E5%86%8C_V1.1.pdf#page=10)）
  - `0xFFF1`（Notify / Write Without Response）用于订阅主控状态、曲线、定时列表、标定和 `2 Hz` 遥测。
  - `0xFFF2`（Read / Notify）默认不可写。
  - `0xFFF3`（Write Without Response）用于手机向主控下发指令。
- **建立连接**时，网页先按特征属性过滤可用通道，优先订阅 `FFF1` 并写入 `FFF3`。订阅成功后发送 `sync`，收到 `state` 帧再发送 `time` 并启用控制区。若 4 秒内未收到状态，网页会断开并提示检查主控固件。
- **帧格式**：换行符 `\n` (`0x0A`) 结尾的紧凑 UTF-8 JSON，手机端按 `<= 20 Bytes` 切片串行发送。
- **`WS-B01` 关键安全规则**：
  1. 严禁发送 `AT+CT`（会修改串口波特率）。
  2. 仅在 `GP15 == 0`（未连接）时发送 AT 指令（`AT+TM` / `AT+BM<name>` / `AT+B401` / `AT+B400` / `AT+CZ`）。
  3. **`ER+7` 防护**：`GP15` 拉高后先保持 `notify_ready = False`，收到手机端首条合法 JSON 指令（如 `{"cmd":"sync"}`）确认 Notify 已开启后才开始推送遥测；若收到 `ER+7` 或断开立即复位为 `False`。
  4. 收发两端自动过滤 `OK` / `ER+*` / `TM+*` / `TD+*` / `TB+*` / `TN+*` / `T4+*` / `TS+*` 行。

---

## 2. 指令清单

### 手机端 → 主控 (`cmd`)

| 指令 | 示例载荷 | 说明 |
| --- | --- | --- |
| `sync` | `{"cmd":"sync"}` | 请求全量快照（下发 `state` + 4 条 `curve` + `scheds`） |
| `time` | `{"cmd":"time","seq":12,"dt":[2026,12,22,1,19,30,0]}` | 按手机本地时间校时（`[Y,M,D,W(0=周一),h,m,s]`），返回含 `timeOk` 的 `state` |
| `pwr` | `{"cmd":"pwr","on":0\|1}` | 开关机（手动切换时清除当前倒计时） |
| `mode` | `{"cmd":"mode","m":0..3,"g":1..4}` | 切换模式 `m` 与 1-based 档位/槽位 `g`（`m<3` 指定 `g` 时退出无级调节） |
| `spd` | `{"cmd":"spd","m":0..2,"v":1..100}` | 设置模式 `0..2` 无级调节百分比 |
| `osc` | `{"cmd":"osc","per":3..12}` | 设置模拟摇头往复周期（秒） |
| `led` | `{"cmd":"led","mode":"always"\|"sleep"}` | 切换 `灯光 · 常亮` / `灯光 · 睡眠`（10s 后 0.5s 渐灭） |
| `curve` | `{"cmd":"curve","slot":1..4,"data":null\|{"per":16,"pts":[[0,30],...]}}` | 写入或清空自定义曲线槽位 `1..4`（2~10 个 `[t,y]` 点） |
| `cd` | `{"cmd":"cd","sec":0..86340}` | 启动（`sec>0`，自收到命令开始按单调时钟计时，目标动作为当前电源取反）或取消（`sec==0`）倒计时 |
| `sched_put` | `{"cmd":"sched_put","item":{...}}` | 新增或更新定时项（最多 8 条） |
| `sched_del` | `{"cmd":"sched_del","id":1}` | 删除指定定时项 |
| `sched_en` | `{"cmd":"sched_en","id":1,"en":0\|1}` | 启用/禁用指定定时项 |
| `fan` | `{"cmd":"fan","stopCut":0\|1}` | 设置 `停转断电`（`1`=切断 12V，`0`=输出 0% PWM） |
| `cal` | `{"cmd":"cal","act":"start"\|"cancel"}` | 启动或取消 TACH 自动标定 |
| `sys` | `{"cmd":"sys","standbyBle":0\|1,"name":"SmartFan","reset":1}` | 修改待机蓝牙策略、广播名称（断开后生效）或恢复出厂设置 |

### 定时数据结构 (`scheds`)

- **单次 (`t: 0`)**：`{"id":1,"en":1,"t":0,"act":0|1,"hm":[23,0],"days":0..127}`（`days=0` 表示执行一次，触发后自动 `en=0`；bit `0`=`周一` .. bit `6`=`周日`）
- **循环 (`t: 1`)**：`{"id":2,"en":1,"t":1,"onS":300,"offS":600,"st":[9,0],"ed":[18,0],"days":0..127}`（`onS`/`offS` 单位秒，支持 `0~59s`、`1~59m`、`1h~23h45m` 每 `15m` 一档，支持跨午夜）

### 主控 → 手机端 (`t`)

| 帧类型 | 示例 / 说明 |
| --- | --- |
| `state` | `{"t":"state","on":0,"m":0,"gears":[2,2,2,1],"stepless":[0,0,0],"speeds":[50,50,50],"oscPer":6,"ledMode":"always","slotMask":0,"fan":{"minPwm":20,"maxPwm":100,"stopCut":0,"maxRpm":1800},"standbyBle":1,"cd":[0,0],"rtcSync":1,"name":"SmartFan"}` |
| `curve` | `{"t":"curve","slot":1..4,"data":null\|{"per":16,"pts":[[0,30],...]}}` |
| `scheds` | `{"t":"scheds","list":[...]}` |
| `tele` | `{"t":"tele","on":1,"m":0,"g":2,"out":50,"rpm":1080,"stall":0,"rtcSync":1,"cd":[0,0],"nxt":[1200,0]}`（`2 Hz` 推送，`nxt` 为最近一次倒计时/定时操作 `[剩余秒数, 0=关/1=开]` 或 `null`） |
| `cal` | `{"t":"cal","st":"run"\|"done"\|"cancel"\|"err","step":3,"tot":10,"pwm":30,"rpm":540,"minPwm":20,"maxRpm":1800,"stopCut":0,"msg":"..."}` |

### 校时与定时状态

- 网页连接后发送 `time`，也可从定时页重试。固件接受 2025–2099 年的有效日历时间，星期必须与日期相符。检测到外置 DS323x 时须写入并回读外置和内置时钟，确认停振标志 OSF 已清除后才返回成功。
- `state.rtcSync` 表示当前时间是否可信。值为 0 时暂停单次和循环计划，继续倒计时，`tele.nxt` 只可能给出倒计时或 `null`。每条 `tele` 都携带 `rtcSync`，运行中失去可信时间时另发一次 `state`。设备明确返回 `nxt=null` 时，网页不自行推算下一次动作。重新校时后按当前时刻重新判断计划。循环计划对比上一次实际观察到的阶段，跨过秒边界仍会执行阶段变化。
- `time.seq` 为可选的 1–65535 整数，固件在对应 `state` 中原样返回。例如请求序号 12 的成功响应含 `"seq":12,"timeOk":1,"rtcSync":1`。网页只接收当前序号的确认，4 秒内未收到时提示重试。旧设备若无 `tele.rtcSync`，仍兼容其普通 `state` 响应。
- `state.timeOk` 只出现在 `time` 的响应里。1 表示本次校时已核验，0 表示失败。例如日期无效时保留此前可信的时间，此时可能同时收到 `timeOk=0` 和 `rtcSync=1`。旧固件可省略 `timeOk`。
- 关机优先于自动标定。标定中收到关机命令或到达关机时间，会先关闭风扇，再发出 `cal` 的 `cancel` 事件。

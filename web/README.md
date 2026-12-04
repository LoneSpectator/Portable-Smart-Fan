# 手机端网页配置控制台骨架 (`web/`)

基于 **React + TypeScript + Vite + Web Bluetooth API** 的纯前端单页应用（无需后端，可部署在任意静态托管或本地 HTTPS/localhost）。

## 浏览器兼容性说明

- **Android**：Chrome / Edge / 三星浏览器原生支持 Web Bluetooth。
- **Desktop**：macOS / Windows 版 Chrome / Edge 可直接调试。
- **iOS / iPadOS**：Safari 不开放 Web Bluetooth，需通过 **Bluefy** 或 **WebBLE** 浏览器打开网页。

## 目录结构

- `src/types/ble.d.ts`：Web Bluetooth 浏览器 API 类型声明
- `src/types/fan.ts`：状态模型（含 `FanProfile`、`CalibrationStatus`、`RtcStatus`、`TimerConfig` 与 TACH 遥测）
- `src/services/bleClient.ts`：`0xFFF0` BLE 透传串口连接、20B 分包发送队列及行解析接口骨架
- `src/components/ConnectionHeader.tsx`：蓝牙连接栏、实测 `RPM` / 逻辑风量 / 硬件 `PWM%` 及堵转告警指示占位
- `src/components/ModeControlPanel.tsx`：电源开关、4 大模式与差异化档位选择占位
- `src/components/CurveEditor.tsx`：自定义风速曲线可视化编辑器占位
- `src/components/RgbSettingsPanel.tsx`：板载全彩 RGB 指示灯 (`GP16`) 颜色、亮度与灯效设置占位
- `src/components/TimerPanel.tsx`：RTC 状态与温度显示、倒计时关机/定时唤醒及待机蓝牙广播开关 (`standbyBle`) 占位
- `src/components/FanProfilePanel.tsx`：多风扇适配档案（预设切换、`minPwm`/`maxPwm`/停转策略）与 TACH 一键自动标定向导占位
- `src/App.tsx`：页面主框架布局

# SmartFan V3.0.0 装配渲染

对应硬件标签 `hardware-v3.0.0`（`9cb4e6d`）。底板两面的铜层、阻焊开窗、丝印和孔位来自定稿版制造导出。49 个顶面贴装位按 [BOM](../SmartFan-V3-SMT-BOM.csv) 和 [CPL](../SmartFan-V3-SMT-CPL.csv) 建模，另装主控、两个按键、两只弯针座和 CR1220 电池。

- 在 Mac 的访达中选中 [SmartFan-V3.usdz](SmartFan-V3.usdz)，按空格后拖动模型查看背面。
- 用 Blender 4.5 LTS 打开 [SmartFan-V3.blend](SmartFan-V3.blend)，在场景菜单中切换以下四个视角，按 F12 渲染。四个场景共用同一块板。场景长度单位为毫米。

| 场景 | 高清图 | 观察位置 |
| --- | --- | --- |
| 01 | [元件面](SmartFan-V3-top.png) | 左侧为输入保护和风扇供电，中间为电池，右侧为降压和 RTC |
| 02 | [按键面](SmartFan-V3-back.png) | SW1 在左，SW2 在右。主控的 FPC 朝向按键，天线朝向 H3 |
| 03 | [接口近景](SmartFan-V3-detail.png) | 白色 J1 和黑色 J3 均向板外出线，J3 偏置导向片靠板面 |
| 04 | [电池座近景](SmartFan-V3-macro.png) | CR1220 正极朝上，R4 已贴装，SJ1 两个焊盘保持断开 |

![元件面](SmartFan-V3-top.png)

![按键面](SmartFan-V3-back.png)

| J1 和 J3 | BT1 和 SJ1 |
| --- | --- |
| ![接口](SmartFan-V3-detail.png) | ![电池与锡桥](SmartFan-V3-macro.png) |

## 用于外壳设计时

板框为 100 × 25 mm，公称板厚 1.6 mm。外壳开孔请使用[按键面 DXF](../SmartFan-V3-mount-buttons.dxf) 或[元件面 DXF](../SmartFan-V3-mount-components.dxf)。USDZ 为便于观察已居中并倾斜，原点与 DXF 不同。

蓝色阻焊、金属表面、器件印字和焊锡形状为示意。主控外观参考 [Waveshare RP2040-BLE](https://www.waveshare.com/rp2040-ble.htm)，J3 参考 [CO975 弯针图](https://www.moddiy.com/product_images/l/817/4_pin_3_pin_2.54mm_pitch_2510_fan_male_angled_connector_black__42306_zoom.jpg)。具体采购件的导向片、焊脚长度、BT1 定位柱和主控贴合情况需实物试装。模型未包含对插线束、排线、紧固件或外壳。装配要求见 [V3 说明](../README.md)。

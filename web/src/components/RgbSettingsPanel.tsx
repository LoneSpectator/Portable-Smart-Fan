import type { LedConfig } from '../types/fan';

interface RgbSettingsPanelProps {
  led: LedConfig;
}

export function RgbSettingsPanel({ led }: RgbSettingsPanelProps) {
  return (
    <section>
      <h2>高亮全彩 RGB 指示灯设置 (待实现)</h2>
      <p>
        状态: {led.en ? '开启' : '关闭'} · 亮度: {led.bri}% · 灯效: {led.fx}
      </p>
      {/* TODO: Implement color pickers, brightness slider, and mode color mapping */}
    </section>
  );
}

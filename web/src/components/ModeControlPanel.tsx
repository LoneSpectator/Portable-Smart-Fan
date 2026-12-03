import { MODE_DESCRIPTORS, type FanModeId } from '../types/fan';

interface ModeControlPanelProps {
  powerOn: boolean;
  activeMode: FanModeId;
  activeGear: number;
  onSelectMode: (mode: FanModeId) => void;
}

export function ModeControlPanel({
  powerOn,
  activeMode,
  activeGear,
  onSelectMode,
}: ModeControlPanelProps) {
  return (
    <section>
      <h2>电源与模式控制 (待实现)</h2>
      <p>
        当前状态: {powerOn ? '运行中' : '已关机'} · 模式 {activeMode} · 档位 {activeGear}
      </p>
      <div>
        {MODE_DESCRIPTORS.map((m) => (
          <button key={m.id} type="button" onClick={() => onSelectMode(m.id)}>
            {m.label} ({m.gears}档)
          </button>
        ))}
      </div>
    </section>
  );
}

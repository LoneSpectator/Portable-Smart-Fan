import type { CurvePoint } from '../types/fan';

interface CurveEditorProps {
  slot: 1 | 2 | 3;
  points: CurvePoint[];
}

export function CurveEditor({ slot, points }: CurveEditorProps) {
  return (
    <section>
      <h2>自定义风速曲线编辑器 (待实现)</h2>
      <p>
        当前槽位: Slot {slot} · 控制点数量: {points.length}
      </p>
      {/* TODO: Implement interactive SVG touch/drag curve canvas and slot sync */}
    </section>
  );
}

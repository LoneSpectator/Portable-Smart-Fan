import { useRef, useState } from 'react';
import type { PointerEvent as ReactPointerEvent } from 'react';
import type { CurvePoint, CustomCurveSlot } from '../types/fan';

interface CurveCanvasProps {
  slotNum: number;
  curve: CustomCurveSlot;
  onChange: (next: CustomCurveSlot) => void;
  onSave: () => void;
  onClear: () => void;
  syncedLabel?: string;
}

const SVG_W = 320;
const SVG_H = 124;
const PAD_X = 18;
const PAD_TOP = 18;
const PAD_BOT = 104;

function toSvgCoords(pts: CurvePoint[]): Array<[number, number]> {
  return pts.map(([tx, wy]) => [
    Math.round(PAD_X + (tx / 100) * (SVG_W - PAD_X * 2)),
    Math.round(PAD_BOT - (wy / 100) * (PAD_BOT - PAD_TOP)),
  ]);
}

export function CurveCanvas({
  slotNum,
  curve,
  onChange,
  onSave,
  onClear,
  syncedLabel,
}: CurveCanvasProps) {
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [dragIdx, setDragIdx] = useState<number | null>(null);

  const updatePointAtEvent = (ev: ReactPointerEvent<SVGSVGElement>, forcedIdx: number | null) => {
    const svg = svgRef.current;
    if (!svg) return;
    const rect = svg.getBoundingClientRect();
    const relX = Math.max(0, Math.min(1, (ev.clientX - rect.left - rect.width * (PAD_X / SVG_W)) / (rect.width * ((SVG_W - PAD_X * 2) / SVG_W))));
    const relY = Math.max(0, Math.min(1, 1 - (ev.clientY - rect.top - rect.height * (PAD_TOP / SVG_H)) / (rect.height * ((PAD_BOT - PAD_TOP) / SVG_H))));

    const idx =
      forcedIdx !== null
        ? forcedIdx
        : Math.min(curve.pts.length - 1, Math.max(0, Math.round(relX * (curve.pts.length - 1))));
    const nextPts: CurvePoint[] = curve.pts.map((pt, i) =>
      i === idx ? [pt[0], Math.round(relY * 100)] : [pt[0], pt[1]],
    );
    onChange({ ...curve, pts: nextPts });
  };

  const handlePointerDown = (ev: ReactPointerEvent<SVGSVGElement>) => {
    ev.currentTarget.setPointerCapture(ev.pointerId);
    const svg = svgRef.current;
    if (!svg) return;
    const rect = svg.getBoundingClientRect();
    const relX = Math.max(0, Math.min(1, (ev.clientX - rect.left - rect.width * (PAD_X / SVG_W)) / (rect.width * ((SVG_W - PAD_X * 2) / SVG_W))));
    const idx = Math.min(curve.pts.length - 1, Math.max(0, Math.round(relX * (curve.pts.length - 1))));
    setDragIdx(idx);
    updatePointAtEvent(ev, idx);
  };

  const handlePointerMove = (ev: ReactPointerEvent<SVGSVGElement>) => {
    if (dragIdx === null) return;
    updatePointAtEvent(ev, dragIdx);
  };

  const handlePointerUp = () => {
    setDragIdx(null);
  };

  const coords = toSvgCoords(curve.pts);
  const polyPoints = coords.map((c) => c.join(',')).join(' ');

  return (
    <div className="curve-wrap">
      <svg
        ref={svgRef}
        className="curve-svg"
        viewBox={`0 0 ${SVG_W} ${SVG_H}`}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerCancel={handlePointerUp}
      >
        <line x1={PAD_X} y1={PAD_TOP} x2={SVG_W - PAD_X} y2={PAD_TOP} stroke="var(--border)" strokeDasharray="3 3" />
        <line x1={PAD_X} y1={(PAD_TOP + PAD_BOT) / 2} x2={SVG_W - PAD_X} y2={(PAD_TOP + PAD_BOT) / 2} stroke="var(--border)" strokeDasharray="3 3" />
        <line x1={PAD_X} y1={PAD_BOT} x2={SVG_W - PAD_X} y2={PAD_BOT} stroke="var(--border)" strokeDasharray="3 3" />
        <text x={PAD_X} y={PAD_TOP - 4} fontSize="9.5" fill="var(--muted-foreground)">100%</text>
        <text x={PAD_X} y={SVG_H - 4} fontSize="9.5" fill="var(--muted-foreground)">0%</text>
        <polyline fill="none" stroke="var(--mode-accent)" strokeWidth="2.5" strokeLinejoin="round" points={polyPoints} />
        {coords.map(([x, y], i) => (
          <g key={i}>
            <circle cx={x} cy={y} r={dragIdx === i ? 6.5 : 5} fill="var(--mode-accent)" />
            <circle cx={x} cy={y} r={2} fill="#fff" />
          </g>
        ))}
      </svg>

      <div className="ctrl-row" style={{ marginTop: 2 }}>
        <div className="ctrl-head">
          <span>循环周期</span>
          <span className="ctrl-val">{curve.per} 秒</span>
        </div>
        <input
          type="range"
          min={5}
          max={60}
          step={1}
          value={curve.per}
          onChange={(e) => onChange({ ...curve, per: Number(e.target.value) })}
        />
      </div>

      <div className="curve-tip">拖动或点击节点调整风量（设 0% 可间歇停转）</div>
      <div className="btn-row">
        <button type="button" className="btn-block danger" onClick={onClear}>
          清空槽位
        </button>
        <button type="button" className="btn-block primary" onClick={onSave}>
          {syncedLabel ?? `写入槽位 ${slotNum}`}
        </button>
      </div>
    </div>
  );
}

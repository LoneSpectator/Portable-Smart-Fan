import { useEffect, useRef } from 'react';
import type { WheelOption } from '../utils/timerUtils';

const ITEM_H = 34;

interface WheelPickerProps {
  options: WheelOption[];
  selectedIndex: number;
  onChange: (index: number, option: WheelOption) => void;
  ariaLabel?: string;
}

export function WheelPicker({ options, selectedIndex, onChange, ariaLabel }: WheelPickerProps) {
  const colRef = useRef<HTMLDivElement | null>(null);
  const timerRef = useRef<number | null>(null);
  const programmaticRef = useRef(false);

  useEffect(() => {
    const el = colRef.current;
    if (!el) return;
    const clamped = Math.max(0, Math.min(options.length - 1, selectedIndex));
    const targetTop = clamped * ITEM_H;
    if (Math.abs(el.scrollTop - targetTop) > 1) {
      programmaticRef.current = true;
      el.scrollTop = targetTop;
      window.setTimeout(() => {
        programmaticRef.current = false;
      }, 60);
    }
  }, [selectedIndex, options.length]);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
    };
  }, []);

  const handleScroll = () => {
    if (programmaticRef.current) return;
    const el = colRef.current;
    if (!el) return;
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
    }
    timerRef.current = window.setTimeout(() => {
      const idx = Math.max(0, Math.min(options.length - 1, Math.round(el.scrollTop / ITEM_H)));
      if (idx !== selectedIndex && options[idx]) {
        onChange(idx, options[idx]);
      }
    }, 65);
  };

  const handlePick = (idx: number) => {
    const el = colRef.current;
    if (el) {
      el.scrollTo({ top: idx * ITEM_H, behavior: 'smooth' });
    }
    if (options[idx]) {
      onChange(idx, options[idx]);
    }
  };

  return (
    <div className="wheel-col" ref={colRef} onScroll={handleScroll} aria-label={ariaLabel}>
      {options.map((opt, idx) => (
        <div
          key={`${opt.value}-${idx}`}
          className={`wheel-item${idx === selectedIndex ? ' selected' : ''}`}
          onClick={() => handlePick(idx)}
        >
          <span>{opt.label}</span>
          {opt.unit ? <span className="wheel-unit">{opt.unit}</span> : null}
        </div>
      ))}
    </div>
  );
}

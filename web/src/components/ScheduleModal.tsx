import { useEffect, useState } from 'react';
import type { ScheduleItem } from '../types/fan';
import {
  DAY_NAMES,
  DUR_OPTIONS,
  HOURS_CLK_OPTIONS,
  MINS_CLK_OPTIONS,
  daysToMask,
  durIndexToSeconds,
  fmtHM,
  fmtWindow,
  formatDaysMask,
  maskToDays,
  secondsToDurIndex,
} from '../utils/timerUtils';
import { WheelPicker } from './WheelPicker';

interface ScheduleModalProps {
  open: boolean;
  editingItem: ScheduleItem | null;
  onClose: () => void;
  onSave: (item: ScheduleItem) => void;
  onDelete: (id: number) => void;
}

export function ScheduleModal({ open, editingItem, onClose, onSave, onDelete }: ScheduleModalProps) {
  const [schedType, setSchedType] = useState<'once' | 'cycle'>('once');
  const [actionOn, setActionOn] = useState(true);
  const [onceH, setOnceH] = useState(8);
  const [onceM, setOnceM] = useState(0);
  const [onDurIdx, setOnDurIdx] = useState(() => secondsToDurIndex(300));
  const [offDurIdx, setOffDurIdx] = useState(() => secondsToDurIndex(600));
  const [startH, setStartH] = useState(9);
  const [startM, setStartM] = useState(0);
  const [endH, setEndH] = useState(18);
  const [endM, setEndM] = useState(0);
  const [periodEdge, setPeriodEdge] = useState<'start' | 'end'>('start');
  const [days, setDays] = useState<number[]>([]);

  useEffect(() => {
    if (!open) return;
    if (!editingItem) {
      setSchedType('once');
      setActionOn(true);
      setOnceH(8);
      setOnceM(0);
      setOnDurIdx(secondsToDurIndex(300));
      setOffDurIdx(secondsToDurIndex(600));
      setStartH(9);
      setStartM(0);
      setEndH(18);
      setEndM(0);
      setPeriodEdge('start');
      setDays([]);
      return;
    }
    setDays(maskToDays(editingItem.days));
    if (editingItem.t === 0) {
      setSchedType('once');
      setActionOn(editingItem.act === 1);
      setOnceH(editingItem.hm[0]);
      setOnceM(editingItem.hm[1]);
    } else {
      setSchedType('cycle');
      setOnDurIdx(secondsToDurIndex(editingItem.onS));
      setOffDurIdx(secondsToDurIndex(editingItem.offS));
      setStartH(editingItem.st[0]);
      setStartM(editingItem.st[1]);
      setEndH(editingItem.ed[0]);
      setEndM(editingItem.ed[1]);
      setPeriodEdge('start');
    }
  }, [open, editingItem]);

  if (!open) return null;

  const daysMask = daysToMask(days);
  const toggleWeekday = (d: number) => {
    setDays((prev) => (prev.includes(d) ? prev.filter((x) => x !== d) : [...prev, d].sort((a, b) => a - b)));
  };

  const handleSave = () => {
    const id = editingItem ? editingItem.id : Date.now() % 90000 + 1;
    if (schedType === 'once') {
      onSave({
        id,
        en: 1,
        t: 0,
        act: actionOn ? 1 : 0,
        hm: [onceH, onceM],
        days: daysMask,
      });
    } else {
      const onS = durIndexToSeconds(onDurIdx);
      const offS = durIndexToSeconds(offDurIdx);
      onSave({
        id,
        en: 1,
        t: 1,
        onS: onS === 0 && offS === 0 ? 60 : onS,
        offS,
        st: [startH, startM],
        ed: [endH, endM],
        days: daysMask,
      });
    }
  };

  return (
    <div className="modal-mask" onClick={onClose}>
      <div className="modal-sheet" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <button type="button" className="text-btn" onClick={onClose}>
            取消
          </button>
          <span className="modal-title">{editingItem ? '编辑定时' : '添加定时'}</span>
          <button type="button" className="text-btn primary" onClick={handleSave}>
            保存
          </button>
        </div>

        <div className="seg-row">
          <button
            type="button"
            className={`seg-btn${schedType === 'once' ? ' active' : ''}`}
            onClick={() => setSchedType('once')}
          >
            单次
          </button>
          <button
            type="button"
            className={`seg-btn${schedType === 'cycle' ? ' active' : ''}`}
            onClick={() => setSchedType('cycle')}
          >
            循环
          </button>
        </div>

        {schedType === 'once' ? (
          <>
            <div className="field-block">
              <div className="field-label">
                <span>执行操作</span>
              </div>
              <div className="seg-row">
                <button
                  type="button"
                  className={`seg-btn${actionOn ? ' active' : ''}`}
                  onClick={() => setActionOn(true)}
                >
                  开启
                </button>
                <button
                  type="button"
                  className={`seg-btn${!actionOn ? ' active' : ''}`}
                  onClick={() => setActionOn(false)}
                >
                  关闭
                </button>
              </div>
            </div>

            <div className="field-block">
              <div className="field-label">
                <span>执行时间</span>
                <span style={{ color: 'var(--mode-accent)', fontFamily: 'var(--font-mono)' }}>
                  {fmtHM(onceH, onceM)}
                </span>
              </div>
              <div className="wheel-box">
                <div className="wheel-highlight" />
                <WheelPicker options={HOURS_CLK_OPTIONS} selectedIndex={onceH} onChange={setOnceH} ariaLabel="小时" />
                <WheelPicker options={MINS_CLK_OPTIONS} selectedIndex={onceM} onChange={setOnceM} ariaLabel="分钟" />
              </div>
            </div>
          </>
        ) : (
          <>
            <div className="dual-wheels">
              <div className="field-block">
                <div className="field-label">
                  <span>开启时长</span>
                  <span style={{ color: 'var(--mode-accent)' }}>{DUR_OPTIONS[onDurIdx]?.label}</span>
                </div>
                <div className="wheel-box">
                  <div className="wheel-highlight" />
                  <WheelPicker
                    options={DUR_OPTIONS}
                    selectedIndex={onDurIdx}
                    onChange={setOnDurIdx}
                    ariaLabel="开启时长"
                  />
                </div>
              </div>
              <div className="field-block">
                <div className="field-label">
                  <span>关闭时长</span>
                  <span style={{ color: 'var(--mode-accent)' }}>{DUR_OPTIONS[offDurIdx]?.label}</span>
                </div>
                <div className="wheel-box">
                  <div className="wheel-highlight" />
                  <WheelPicker
                    options={DUR_OPTIONS}
                    selectedIndex={offDurIdx}
                    onChange={setOffDurIdx}
                    ariaLabel="关闭时长"
                  />
                </div>
              </div>
            </div>

            <div className="field-block">
              <div className="field-label">
                <span>循环时段</span>
                <span style={{ color: 'var(--mode-accent)', fontFamily: 'var(--font-mono)' }}>
                  {fmtWindow(startH, startM, endH, endM)}
                </span>
              </div>
              <div className="period-tabs">
                <button
                  type="button"
                  className={`period-tab${periodEdge === 'start' ? ' active' : ''}`}
                  onClick={() => setPeriodEdge('start')}
                >
                  <span className="period-tab-lbl">开启时刻</span>
                  <span className="period-tab-val">{fmtHM(startH, startM)}</span>
                </button>
                <button
                  type="button"
                  className={`period-tab${periodEdge === 'end' ? ' active' : ''}`}
                  onClick={() => setPeriodEdge('end')}
                >
                  <span className="period-tab-lbl">关闭时刻</span>
                  <span className="period-tab-val">{fmtHM(endH, endM)}</span>
                </button>
              </div>
              <div className="wheel-box">
                <div className="wheel-highlight" />
                <WheelPicker
                  options={HOURS_CLK_OPTIONS}
                  selectedIndex={periodEdge === 'start' ? startH : endH}
                  onChange={(idx) => (periodEdge === 'start' ? setStartH(idx) : setEndH(idx))}
                  ariaLabel="时段小时"
                />
                <WheelPicker
                  options={MINS_CLK_OPTIONS}
                  selectedIndex={periodEdge === 'start' ? startM : endM}
                  onChange={(idx) => (periodEdge === 'start' ? setStartM(idx) : setEndM(idx))}
                  ariaLabel="时段分钟"
                />
              </div>
            </div>
          </>
        )}

        <div className="field-block">
          <div className="field-label">
            <span>重复</span>
            <span style={{ color: 'var(--mode-accent)' }}>{formatDaysMask(daysMask)}</span>
          </div>
          <div className="repeat-wrap">
            <button
              type="button"
              className={`once-chip${days.length === 0 ? ' active' : ''}`}
              onClick={() => setDays([])}
            >
              执行一次
            </button>
            <div className="day-grid">
              {DAY_NAMES.map((label, idx) => (
                <button
                  key={label}
                  type="button"
                  className={`day-chip${days.includes(idx) ? ' active' : ''}`}
                  onClick={() => toggleWeekday(idx)}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        </div>

        {editingItem ? (
          <button
            type="button"
            className="btn-block danger"
            onClick={() => onDelete(editingItem.id)}
          >
            删除此定时
          </button>
        ) : null}
      </div>
    </div>
  );
}

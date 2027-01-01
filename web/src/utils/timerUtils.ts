import type { ClockSyncPhase, FanStateSnapshot, ScheduleItem, TelemetryFrame } from '../types/fan';

export interface WheelOption {
  value: number;
  label: string;
  unit?: string;
}

export const DAY_NAMES = ['周一', '周二', '周三', '周四', '周五', '周六', '周日'] as const;

export const HOURS_24_OPTIONS: WheelOption[] = Array.from({ length: 24 }, (_, i) => ({
  value: i,
  label: String(i).padStart(2, '0'),
  unit: '小时',
}));

export const MINS_60_OPTIONS: WheelOption[] = Array.from({ length: 60 }, (_, i) => ({
  value: i,
  label: String(i).padStart(2, '0'),
  unit: '分钟',
}));

export const HOURS_CLK_OPTIONS: WheelOption[] = Array.from({ length: 24 }, (_, i) => ({
  value: i,
  label: String(i).padStart(2, '0'),
  unit: '时',
}));

export const MINS_CLK_OPTIONS: WheelOption[] = Array.from({ length: 60 }, (_, i) => ({
  value: i,
  label: String(i).padStart(2, '0'),
  unit: '分',
}));

/**
 * 构建循环开启/关闭时长选项:
 * 0-59 秒 (60项) -> 1-59 分钟 (59项) -> 1 小时..23 小时 45 分 (每15分钟一档, 92项)
 * 总计 211 项
 */
export const DUR_OPTIONS: WheelOption[] = (() => {
  const out: WheelOption[] = [];
  for (let s = 0; s <= 59; s++) {
    out.push({ value: s, label: `${s} 秒` });
  }
  for (let m = 1; m <= 59; m++) {
    out.push({ value: m * 60, label: `${m} 分钟` });
  }
  for (let totalMin = 60; totalMin <= 23 * 60 + 45; totalMin += 15) {
    const h = Math.floor(totalMin / 60);
    const m = totalMin % 60;
    out.push({
      value: totalMin * 60,
      label: m === 0 ? `${h} 小时` : `${h} 小时 ${m} 分`,
    });
  }
  return out;
})();

export function secondsToDurIndex(sec: number): number {
  let bestIdx = 0;
  let bestDiff = Infinity;
  for (let i = 0; i < DUR_OPTIONS.length; i++) {
    const diff = Math.abs(DUR_OPTIONS[i].value - sec);
    if (diff < bestDiff) {
      bestDiff = diff;
      bestIdx = i;
    }
  }
  return bestIdx;
}

export function durIndexToSeconds(idx: number): number {
  const clamped = Math.max(0, Math.min(DUR_OPTIONS.length - 1, idx));
  return DUR_OPTIONS[clamped].value;
}

export function formatDurationSeconds(sec: number): string {
  const idx = secondsToDurIndex(sec);
  return DUR_OPTIONS[idx].label;
}

export function fmtHM(h: number, m: number): string {
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;
}

export function fmtWindow(sh: number, sm: number, eh: number, em: number): string {
  const cross = eh * 60 + em <= sh * 60 + sm;
  return `${fmtHM(sh, sm)} - ${cross ? '次日 ' : ''}${fmtHM(eh, em)}`;
}

export function maskToDays(mask: number): number[] {
  const out: number[] = [];
  for (let i = 0; i < 7; i++) {
    if (mask & (1 << i)) out.push(i);
  }
  return out;
}

export function daysToMask(days: number[]): number {
  let mask = 0;
  for (const d of days) {
    if (d >= 0 && d < 7) mask |= 1 << d;
  }
  return mask;
}

export function formatDaysMask(mask: number): string {
  const days = maskToDays(mask);
  if (days.length === 0) return '执行一次';
  if (days.length === 7) return '每天';
  if (days.length === 5 && days.join(',') === '0,1,2,3,4') return '周一至周五';
  if (days.length === 2 && days.join(',') === '5,6') return '周六、周日';
  return days.map((d) => DAY_NAMES[d]).join('、');
}

export function formatNearestAction(nxt: [number, 0 | 1] | null): string | null {
  if (!nxt) return null;
  const [remSec, act] = nxt;
  if (!Number.isFinite(remSec) || remSec <= 0) return null;
  const actionWord = act === 1 ? '开机' : '关机';
  if (remSec < 60) return `${remSec}s 后${actionWord}`;
  const mins = Math.ceil(remSec / 60);
  if (mins < 60) return `${mins}m 后${actionWord}`;
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  if (h < 24) return `${h}h${m > 0 ? `${m}m` : ''} 后${actionWord}`;
  const d = Math.floor(h / 24);
  const rh = h % 24;
  return `${d}d${rh > 0 ? `${rh}h` : ''} 后${actionWord}`;
}

function nextHmDiffSec(now: Date, hm: [number, number], daysMask: number): number {
  const curWday = (now.getDay() + 6) % 7;
  const curSec = now.getHours() * 3600 + now.getMinutes() * 60 + now.getSeconds();
  const targetSec = hm[0] * 3600 + hm[1] * 60;
  if (daysMask === 0) {
    let diff = targetSec - curSec;
    if (diff <= 0) diff += 86400;
    return diff;
  }
  for (let offset = 0; offset <= 7; offset++) {
    const wk = (curWday + offset) % 7;
    if (!(daysMask & (1 << wk))) continue;
    const diff = offset * 86400 + (targetSec - curSec);
    if (diff > 0) return diff;
  }
  return Infinity;
}

export function computeNearestAction(
  cd: [number, 0 | 1],
  scheds: ScheduleItem[],
  now: Date = new Date(),
): [number, 0 | 1] | null {
  let bestSec = Infinity;
  let bestAct: 0 | 1 = 0;

  if (cd[0] > 0) {
    bestSec = cd[0];
    bestAct = cd[1];
  }

  const curWday = (now.getDay() + 6) % 7;
  const curSec = now.getHours() * 3600 + now.getMinutes() * 60 + now.getSeconds();

  for (const item of scheds) {
    if (!item.en) continue;
    if (item.t === 0) {
      const diff = nextHmDiffSec(now, item.hm, item.days);
      if (diff < bestSec) {
        bestSec = diff;
        bestAct = item.act;
      }
    } else {
      const stSec = item.st[0] * 3600 + item.st[1] * 60;
      const edSec = item.ed[0] * 3600 + item.ed[1] * 60;
      const dayMatch = (mask: number, wk: number) => mask === 0 || Boolean(mask & (1 << wk));
      let inWin = false;
      let elapsed = 0;
      let remEnd = 0;
      if (edSec > stSec) {
        if (dayMatch(item.days, curWday) && curSec >= stSec && curSec < edSec) {
          inWin = true;
          elapsed = curSec - stSec;
          remEnd = edSec - curSec;
        }
      } else {
        if (curSec >= stSec && dayMatch(item.days, curWday)) {
          inWin = true;
          elapsed = curSec - stSec;
          remEnd = 86400 - curSec + edSec;
        } else if (curSec < edSec && dayMatch(item.days, (curWday + 6) % 7)) {
          inWin = true;
          elapsed = 86400 - stSec + curSec;
          remEnd = edSec - curSec;
        }
      }
      if (inWin) {
        const period = item.onS + item.offS;
        let candSec = remEnd;
        let candAct: 0 | 1 = 0;
        if (item.onS > 0 && item.offS > 0 && period > 0) {
          const pos = elapsed % period;
          const edgeSec = pos < item.onS ? item.onS - pos : period - pos;
          if (edgeSec < remEnd) {
            candSec = edgeSec;
            candAct = pos < item.onS ? 0 : 1;
          }
        }
        if (candSec < bestSec) {
          bestSec = candSec;
          bestAct = candAct;
        }
      } else {
        const startDiff = nextHmDiffSec(now, item.st, item.days);
        if (startDiff < bestSec) {
          bestSec = startDiff;
          bestAct = item.onS > 0 ? 1 : 0;
        }
      }
    }
  }

  return Number.isFinite(bestSec) ? [bestSec, bestAct] : null;
}

/** An untrusted clock suspends schedules, even if old telemetry still lists one. */
export function getTimerStatus(
  state: Pick<FanStateSnapshot, 'rtcSync' | 'timeOk' | 'cd'>,
  scheds: ScheduleItem[],
  reported: TelemetryFrame['nxt'],
  now: Date,
  clockSync: ClockSyncPhase = 'idle',
) {
  if (state.rtcSync === 0) {
    let reason = '风扇时钟未同步';
    if (clockSync === 'timeout') reason = '未收到校时确认';
    else if (state.timeOk === 0) reason = '校时失败';
    return {
      clockWarning: reason + '，单次和循环定时已暂停。倒计时不受影响。',
      nearestText: reported === null ? null : formatNearestAction(state.cd),
    };
  }
  // Only the demo and older devices missing nxt may use a local estimate.
  let nearest = reported;
  if (nearest === undefined) {
    nearest = clockSync === 'idle' ? computeNearestAction(state.cd, scheds, now) : state.cd;
  }
  let clockWarning = null;
  if (clockSync === 'timeout') clockWarning = '未收到校时确认，请重试。倒计时不受影响。';
  else if (clockSync === 'pending') clockWarning = '正在等待风扇确认时间。';
  else if (state.timeOk === 0) clockWarning = '上次校时失败，定时仍按风扇当前时间运行。';
  return { clockWarning, nearestText: formatNearestAction(nearest) };
}

export function formatCountdownClock(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
}

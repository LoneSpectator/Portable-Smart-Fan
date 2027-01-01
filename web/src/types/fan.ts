export type FanModeId = 0 | 1 | 2 | 3;

export type LedMode = 'always' | 'sleep';
export type ClockSyncPhase = 'idle' | 'pending' | 'timeout';

export type CurvePoint = [number, number];

export interface CustomCurveSlot {
  per: number;
  pts: CurvePoint[];
}

export interface OnceSchedule {
  id: number;
  en: 0 | 1;
  t: 0;
  act: 0 | 1;
  hm: [number, number];
  days: number; // bitmask 0..127 (bit 0 = 周一 .. bit 6 = 周日, 0 = 执行一次)
}

export interface CycleSchedule {
  id: number;
  en: 0 | 1;
  t: 1;
  onS: number; // seconds
  offS: number; // seconds
  st: [number, number];
  ed: [number, number];
  days: number;
}

export type ScheduleItem = OnceSchedule | CycleSchedule;

export interface FanProfileSummary {
  minPwm: number;
  maxPwm: number;
  stopCut: 0 | 1;
  maxRpm: number;
}

export interface FanStateSnapshot {
  on: 0 | 1;
  m: FanModeId;
  gears: [number, number, number, number]; // 1..4 per mode
  stepless: [0 | 1, 0 | 1, 0 | 1];
  speeds: [number, number, number];
  oscPer: number;
  ledMode: LedMode;
  slotMask: number;
  fan: FanProfileSummary;
  standbyBle: 0 | 1;
  cd: [number, 0 | 1]; // [rem_s, act]
  rtcSync?: 0 | 1; // Trust in the fan's current wall clock.
  timeOk?: 0 | 1; // Result of the latest time command, absent on older firmware.
  name: string;
}

export interface TelemetryFrame {
  on: 0 | 1;
  m: FanModeId;
  g: number;
  out: number;
  rpm: number;
  stall: 0 | 1;
  cd: [number, 0 | 1];
  rtcSync?: 0 | 1; // Newer firmware repeats clock trust on every notification.
  nxt?: [number, 0 | 1] | null; // null explicitly means no scheduled action.
}

export interface CalibrationEvent {
  st: 'idle' | 'run' | 'done' | 'cancel' | 'err';
  step: number;
  tot: number;
  pwm: number;
  rpm: number;
  minPwm?: number;
  maxRpm?: number;
  stopCut?: 0 | 1;
  msg?: string;
}

export const MODE_THEMES: Record<
  FanModeId,
  { name: string; hue: number; sat: number; accentL: number; maxL: number; minL: number }
> = {
  0: { name: '匀速', hue: 214, sat: 84, accentL: 51, maxL: 85, minL: 50 },
  1: { name: '摇头', hue: 38, sat: 90, accentL: 44, maxL: 86, minL: 45 },
  2: { name: '自然', hue: 150, sat: 84, accentL: 30, maxL: 78, minL: 29 },
  3: { name: '自定义', hue: 271, sat: 82, accentL: 52, maxL: 88, minL: 52 },
};

export const GEAR_SATS = [0.25, 0.5, 0.75, 1.0] as const;

export function ledHsl(mode: FanModeId, sat01: number): string {
  const obj = MODE_THEMES[mode];
  const clamped = Math.max(0, Math.min(1, (sat01 - 0.15) / 0.85));
  const l = Math.round(obj.maxL - clamped * (obj.maxL - obj.minL));
  const s = Math.round(45 + clamped * (obj.sat - 45));
  return `hsl(${obj.hue}, ${s}%, ${l}%)`;
}

export function makeDefaultState(): FanStateSnapshot {
  return {
    on: 1,
    m: 0,
    gears: [1, 1, 1, 1],
    stepless: [0, 0, 0],
    speeds: [25, 25, 25],
    oscPer: 6,
    ledMode: 'always',
    slotMask: 0,
    fan: { minPwm: 20, maxPwm: 100, stopCut: 0, maxRpm: 1800 },
    standbyBle: 1,
    cd: [0, 0],
    rtcSync: 1,
    name: 'SmartFan',
  };
}

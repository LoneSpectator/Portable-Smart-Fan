export type FanMode = 'constant' | 'oscillation' | 'scene' | 'custom';

export type FanModeId = 0 | 1 | 2 | 3;

export type CurvePoint = [number, number];

export type ZeroStopMode = 'pwm0' | 'mosfet';

export type WakeMode = 'none' | 'countdown' | 'clock';

export interface FanProfile {
  preset: string;
  minPwm: number;
  maxPwm: number;
  zeroStop: ZeroStopMode;
  kickPct: number;
  kickMs: number;
  ppr: number;
  freq: number;
  rpmCurve: Array<[number, number]>;
}

export interface CalibrationStatus {
  state: 'idle' | 'running' | 'done' | 'cancelled' | 'err';
  step: number;
  total: number;
  pwm: number;
  rpm: number;
}

export interface RtcStatus {
  ext: boolean;
  synced: boolean;
  temp: number | null;
}

export interface TimerConfig {
  offMin: number;
  wakeMode: WakeMode;
  wakeMin: number;
  wakeAt: string;
  repeat: boolean;
  standbyBle: boolean;
}

export interface LedConfig {
  en: boolean;
  bri: number;
  fx: 'solid' | 'breathe' | 'wind';
  ovr: boolean;
  col: string;
  mcols: [string, string, string, string];
}

export interface FanTelemetry {
  out: number;    // Normalized logical speed (%)
  pwm: number;    // Mapped hardware PWM duty (%)
  rpm: number;    // Measured 4-wire TACH speed
  stall: boolean; // Blocked-rotor alert flag
  offRem?: number;
  temp?: number | null;
}

export interface FanState {
  on: boolean;
  m: FanModeId;
  g: number;
  fan: FanProfile;
  led: LedConfig;
  rtc: RtcStatus;
  timer: TimerConfig;
  name: string;
}

export const MODE_DESCRIPTORS: Array<{ id: FanModeId; key: FanMode; label: string; gears: number }> = [
  { id: 0, key: 'constant', label: '匀速风', gears: 5 },
  { id: 1, key: 'oscillation', label: '模拟摇头', gears: 4 },
  { id: 2, key: 'scene', label: '模拟场景', gears: 4 },
  { id: 3, key: 'custom', label: '自定义曲线', gears: 3 },
];

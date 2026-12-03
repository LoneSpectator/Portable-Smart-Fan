import { useState } from 'react';
import { ConnectionHeader } from './components/ConnectionHeader';
import { CurveEditor } from './components/CurveEditor';
import { FanProfilePanel } from './components/FanProfilePanel';
import { ModeControlPanel } from './components/ModeControlPanel';
import { RgbSettingsPanel } from './components/RgbSettingsPanel';
import { TimerPanel } from './components/TimerPanel';
import type { CalibrationStatus, FanModeId, FanState, TimerConfig } from './types/fan';

const INITIAL_STATE: FanState = {
  on: true,
  m: 0,
  g: 2,
  fan: {
    preset: 'noctua_a12x25_g2',
    minPwm: 20,
    maxPwm: 100,
    zeroStop: 'pwm0',
    kickPct: 35,
    kickMs: 250,
    ppr: 2,
    freq: 25000,
    rpmCurve: [
      [20, 360],
      [40, 750],
      [60, 1100],
      [80, 1450],
      [100, 1800],
    ],
  },
  led: {
    en: true,
    bri: 80,
    fx: 'solid',
    ovr: false,
    col: '#00B4FF',
    mcols: ['#00B4FF', '#10B981', '#F59E0B', '#A855F7'],
  },
  rtc: {
    ext: true,
    synced: false,
    temp: 25.5,
  },
  timer: {
    offMin: 0,
    wakeMode: 'none',
    wakeMin: 0,
    wakeAt: '07:30',
    repeat: false,
    standbyBle: true,
  },
  name: 'SmartFan-BLE',
};

const INITIAL_CAL: CalibrationStatus = {
  state: 'idle',
  step: 0,
  total: 10,
  pwm: 0,
  rpm: 0,
};

export function App() {
  const [state, setState] = useState<FanState>(INITIAL_STATE);

  const handleSelectMode = (mode: FanModeId) => {
    setState((prev) => ({ ...prev, m: mode, g: 1 }));
  };

  const handleUpdateTimer = (nextTimer: TimerConfig) => {
    setState((prev) => ({ ...prev, timer: nextTimer }));
  };

  return (
    <main>
      <ConnectionHeader
        deviceName={state.name}
        connected={false}
        telemetry={{ out: 40, pwm: 52, rpm: 960, stall: false }}
        onConnect={() => {
          // TODO: Connect via BleFanClient & send {"cmd":"time",...} after sync
        }}
      />
      <ModeControlPanel
        powerOn={state.on}
        activeMode={state.m}
        activeGear={state.g}
        onSelectMode={handleSelectMode}
      />
      <CurveEditor
        slot={1}
        points={[
          [0, 30],
          [50, 85],
          [100, 30],
        ]}
      />
      <RgbSettingsPanel led={state.led} />
      <TimerPanel
        rtc={state.rtc}
        timer={state.timer}
        onUpdateTimer={handleUpdateTimer}
      />
      <FanProfilePanel
        profile={state.fan}
        calibration={INITIAL_CAL}
        onStartCalibration={() => {
          // TODO: Dispatch {"cmd":"cal","action":"start"} via BleFanClient
        }}
      />
    </main>
  );
}

export default App;

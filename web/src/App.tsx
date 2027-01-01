import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Clock, Fan, Settings, Wind } from 'lucide-react';
import { CurveCanvas } from './components/CurveCanvas';
import { ScheduleModal } from './components/ScheduleModal';
import { WheelPicker } from './components/WheelPicker';
import { BleFanClient, makeTimeCommand } from './services/bleClient';
import type {
  CalibrationEvent,
  ClockSyncPhase,
  CustomCurveSlot,
  FanModeId,
  FanStateSnapshot,
  ScheduleItem,
  TelemetryFrame,
} from './types/fan';
import { GEAR_SATS, MODE_THEMES, ledHsl, makeDefaultState } from './types/fan';
import {
  HOURS_24_OPTIONS,
  MINS_60_OPTIONS,
  fmtHM,
  fmtWindow,
  formatCountdownClock,
  formatDaysMask,
  formatDurationSeconds,
  getTimerStatus,
} from './utils/timerUtils';

const DEMO_ENABLED =
  typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('demo') === '1';

const INITIAL_CURVES: Array<CustomCurveSlot | null> = [null, null, null, null];

export function App() {
  const [connected, setConnected] = useState(DEMO_ENABLED);
  const [connecting, setConnecting] = useState(false);
  const [banner, setBanner] = useState<{ kind: 'warn' | 'error'; text: string } | null>(() => {
    if (!DEMO_ENABLED && !BleFanClient.isSupported()) {
      return {
        kind: 'warn',
        text: '当前环境未开放 Web Bluetooth，请通过 HTTPS 使用 Chrome / Edge / Bluefy 打开。',
      };
    }
    return null;
  });

  const [state, setState] = useState<FanStateSnapshot>(() => makeDefaultState());
  const [clockSync, setClockSync] = useState<ClockSyncPhase>('idle');
  const [curves, setCurves] = useState<Array<CustomCurveSlot | null>>(INITIAL_CURVES);
  const [scheds, setScheds] = useState<ScheduleItem[]>(() =>
    DEMO_ENABLED
      ? [
          { id: 1, en: 1, t: 0, act: 0, hm: [23, 0], days: 127 },
          { id: 2, en: 0, t: 1, onS: 300, offS: 600, st: [9, 0], ed: [18, 0], days: 31 },
        ]
      : [],
  );
  const [tele, setTele] = useState<TelemetryFrame>({
    on: DEMO_ENABLED ? 1 : 0,
    m: 0,
    g: 1,
    out: DEMO_ENABLED ? 25 : 0,
    rpm: DEMO_ENABLED ? 720 : 0,
    stall: 0,
    cd: [0, 0],
    nxt: null,
  });

  const [activeTab, setActiveTab] = useState<0 | 1 | 2>(0);
  const [cdHour, setCdHour] = useState(1);
  const [cdMin, setCdMin] = useState(30);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingSched, setEditingSched] = useState<ScheduleItem | null>(null);
  const [nameDraft, setNameDraft] = useState('SmartFan');
  const [nameSavedTip, setNameSavedTip] = useState(false);
  const [calStatus, setCalStatus] = useState<CalibrationEvent>({
    st: 'idle',
    step: 0,
    tot: 10,
    pwm: 0,
    rpm: 0,
  });
  const [resetArm, setResetArm] = useState(false);
  const [curveSyncLabel, setCurveSyncLabel] = useState<string | null>(null);
  const [ledAwake, setLedAwake] = useState(true);
  const [ledFading, setLedFading] = useState(false);
  const [nowTick, setNowTick] = useState(() => Date.now());

  const clientRef = useRef<BleFanClient | null>(null);
  const sleepTimerRef = useRef<number | null>(null);
  const speedThrottleRef = useRef<number | null>(null);
  const oscThrottleRef = useRef<number | null>(null);
  const resetTimerRef = useRef<number | null>(null);

  const pokeLed = useCallback(
    (forceMode?: 'always' | 'sleep') => {
      const mode = forceMode ?? state.ledMode;
      if (sleepTimerRef.current !== null) {
        window.clearTimeout(sleepTimerRef.current);
        sleepTimerRef.current = null;
      }
      setLedAwake(true);
      setLedFading(false);
      if (mode === 'sleep' && state.on === 1) {
        sleepTimerRef.current = window.setTimeout(() => {
          setLedAwake(false);
          setLedFading(true);
        }, 10000);
      }
    },
    [state.ledMode, state.on],
  );

  // Clean up timers on unmount
  useEffect(() => {
    return () => {
      if (sleepTimerRef.current !== null) window.clearTimeout(sleepTimerRef.current);
      if (speedThrottleRef.current !== null) window.clearTimeout(speedThrottleRef.current);
      if (oscThrottleRef.current !== null) window.clearTimeout(oscThrottleRef.current);
      if (resetTimerRef.current !== null) window.clearTimeout(resetTimerRef.current);
      clientRef.current?.disconnect().catch(() => {});
    };
  }, []);

  // Periodic local countdown tick (1 Hz) so UI stays smooth in demo & between telemetry frames
  useEffect(() => {
    if (!connected) return;
    const id = window.setInterval(() => {
      setNowTick(Date.now());
      setState((prev) => {
        if (prev.cd[0] <= 0) return prev;
        const nextRem = Math.max(0, prev.cd[0] - 1);
        return { ...prev, cd: [nextRem, prev.cd[1]] };
      });
    }, 1000);
    return () => window.clearInterval(id);
  }, [connected]);

  const sendCmd = useCallback((payload: Record<string, unknown>) => {
    const client = clientRef.current;
    if (DEMO_ENABLED || !client) return;
    client.sendCommand(payload).catch(() => {
      if (clientRef.current !== client) return;
      setBanner({ kind: 'error', text: '指令发送失败，请检查蓝牙连接' });
    });
  }, []);

  const handleIncomingFrame = useCallback((rawLine: string) => {
    try {
      const msg = JSON.parse(rawLine) as Record<string, unknown>;
      const t = msg.t;
      if (t === 'state') {
        const next = msg as unknown as FanStateSnapshot;
        setState((prev) => ({
          ...prev,
          ...next,
          fan: { ...prev.fan, ...(next.fan || {}) },
        }));
        setNameDraft(next.name || 'SmartFan');
      } else if (t === 'curve') {
        const slot = Number(msg.slot);
        if (slot >= 1 && slot <= 4) {
          setCurves((prev) => {
            const copy = [...prev];
            copy[slot - 1] = (msg.data as CustomCurveSlot | null) ?? null;
            return copy;
          });
        }
      } else if (t === 'scheds') {
        if (Array.isArray(msg.list)) {
          setScheds(msg.list as ScheduleItem[]);
        }
      } else if (t === 'tele') {
        const nextTele = msg as unknown as TelemetryFrame;
        setTele(nextTele);
        setState((prev) => ({
          ...prev,
          on: nextTele.on,
          m: nextTele.m,
          cd: nextTele.cd ?? prev.cd,
          rtcSync: nextTele.rtcSync ?? prev.rtcSync,
        }));
      } else if (t === 'cal') {
        const ev = msg as unknown as CalibrationEvent;
        setCalStatus(ev);
      }
    } catch {
      // Ignore malformed frame
    }
  }, []);

  const handleConnectToggle = async () => {
    if (DEMO_ENABLED) {
      setConnected((v) => !v);
      return;
    }
    if (connected) {
      await clientRef.current?.disconnect();
      clientRef.current = null;
      setConnected(false);
      setModalOpen(false);
      return;
    }
    if (!BleFanClient.isSupported()) {
      setBanner({
        kind: 'warn',
        text: '当前浏览器不支持 Web Bluetooth，请通过 HTTPS 使用 Chrome / Edge / Bluefy。',
      });
      return;
    }
    setBanner(null);
    setConnecting(true);
    // A newly connected fan may run older firmware without a time command result.
    setClockSync('idle');
    setTele((prev) => ({ ...prev, nxt: null }));
    setState((prev) => ({ ...prev, rtcSync: undefined, timeOk: undefined }));
    try {
      const client = new BleFanClient({
        onFrame: (line) => {
          if (clientRef.current === client) handleIncomingFrame(line);
        },
        onClockSync: (phase) => {
          if (clientRef.current !== client) return;
          setClockSync(phase);
          if (phase === 'pending') {
            setTele((prev) => ({ ...prev, nxt: null }));
            setState((prev) => ({ ...prev, timeOk: undefined }));
          }
        },
        onDisconnect: () => {
          if (clientRef.current !== client) return;
          clientRef.current = null;
          setConnected(false);
          setModalOpen(false);
        },
      });
      clientRef.current = client;
      // The initial state frame already supplied the name, even if the OS cached an older one.
      await client.connect();
      setConnected(true);
      pokeLed();
    } catch (err) {
      clientRef.current = null;
      const text = err instanceof Error ? err.message : '连接已取消或失败';
      if (!(err instanceof DOMException && /cancelled|canceled/i.test(text))) {
        setBanner({ kind: 'error', text });
      }
    } finally {
      setConnecting(false);
    }
  };

  // Current visual saturation & theme
  const activeMode = state.m;
  const activeGearIdx = Math.max(0, Math.min(3, (state.gears[activeMode] ?? 1) - 1));
  const isBuiltInMode = activeMode !== 3;
  const isStepless = isBuiltInMode && state.stepless[activeMode] === 1;
  const currentSat =
    isBuiltInMode && isStepless
      ? Math.max(0.15, Math.min(1, state.speeds[activeMode] / 100))
      : GEAR_SATS[activeGearIdx];

  const theme = MODE_THEMES[activeMode];
  const appVars = {
    '--mode-accent': `hsl(${theme.hue}, ${theme.sat}%, ${theme.accentL}%)`,
    '--mode-led': state.on === 1 ? ledHsl(activeMode, currentSat) : 'var(--muted-foreground)',
    '--mode-soft': `hsla(${theme.hue}, ${theme.sat}%, ${theme.accentL}%, 0.12)`,
  } as React.CSSProperties;

  const filledSlotCount = useMemo(() => curves.filter(Boolean).length, [curves]);

  // Display speed/RPM (real telemetry when connected via BLE; modeled in ?demo=1)
  const effectiveOut = useMemo((): number => {
    if (state.on !== 1) return 0;
    if (!DEMO_ENABLED) return tele.out;
    if (activeMode !== 3) return state.speeds[activeMode];
    const slot = curves[activeGearIdx];
    if (!slot || slot.pts.length === 0) return 0;
    return Math.round(slot.pts.reduce((sum, p) => sum + p[1], 0) / slot.pts.length);
  }, [state, tele.out, activeMode, activeGearIdx, curves]);

  const effectiveRpm = useMemo(() => {
    if (state.on !== 1) return 0;
    if (!DEMO_ENABLED) return tele.rpm;
    return effectiveOut > 0 ? Math.round(360 + effectiveOut * 14.4) : 0;
  }, [state.on, tele.rpm, effectiveOut]);

  const { nearestText, clockWarning } = getTimerStatus(
    state, scheds, DEMO_ENABLED ? undefined : tele.nxt, new Date(nowTick), clockSync,
  );

  const handleTogglePower = () => {
    const nextOn: 0 | 1 = state.on === 1 ? 0 : 1;
    setState((prev) => ({ ...prev, on: nextOn, cd: [0, prev.cd[1]] }));
    if (nextOn === 1) pokeLed();
    sendCmd({ cmd: 'pwr', on: nextOn });
  };

  const handleToggleLed = () => {
    const nextMode = state.ledMode === 'always' ? 'sleep' : 'always';
    setState((prev) => ({ ...prev, ledMode: nextMode }));
    pokeLed(nextMode);
    sendCmd({ cmd: 'led', mode: nextMode });
  };

  const handleSelectMode = (mode: FanModeId) => {
    setState((prev) => ({ ...prev, m: mode }));
    setCurveSyncLabel(null);
    pokeLed();
    sendCmd({ cmd: 'mode', m: mode });
  };

  const handleSelectGear = (gear1: number) => {
    setState((prev) => {
      const gears: [number, number, number, number] = [...prev.gears] as [number, number, number, number];
      gears[activeMode] = gear1;
      const stepless: [0 | 1, 0 | 1, 0 | 1] = [...prev.stepless] as [0 | 1, 0 | 1, 0 | 1];
      const speeds: [number, number, number] = [...prev.speeds] as [number, number, number];
      if (activeMode !== 3) {
        stepless[activeMode] = 0;
        speeds[activeMode] = gear1 * 25;
      }
      return { ...prev, gears, stepless, speeds };
    });
    setCurveSyncLabel(null);
    pokeLed();
    sendCmd({ cmd: 'mode', m: activeMode, g: gear1 });
  };

  const handleSpeedSlide = (val: number) => {
    if (activeMode === 3) return;
    const m: 0 | 1 | 2 = activeMode;
    setState((prev) => {
      const stepless: [0 | 1, 0 | 1, 0 | 1] = [...prev.stepless] as [0 | 1, 0 | 1, 0 | 1];
      const speeds: [number, number, number] = [...prev.speeds] as [number, number, number];
      stepless[m] = 1;
      speeds[m] = val;
      return { ...prev, stepless, speeds };
    });
    pokeLed();
    if (speedThrottleRef.current !== null) window.clearTimeout(speedThrottleRef.current);
    speedThrottleRef.current = window.setTimeout(() => {
      sendCmd({ cmd: 'spd', m, v: val });
    }, 90);
  };

  const handleOscSlide = (per: number) => {
    setState((prev) => ({ ...prev, oscPer: per }));
    pokeLed();
    if (oscThrottleRef.current !== null) window.clearTimeout(oscThrottleRef.current);
    oscThrottleRef.current = window.setTimeout(() => {
      sendCmd({ cmd: 'osc', per });
    }, 90);
  };

  const activeSlotCurve = activeMode === 3 ? curves[activeGearIdx] : null;

  const handleCreateCurve = () => {
    const starter: CustomCurveSlot = {
      per: 16,
      pts: [
        [0, 30],
        [25, 75],
        [50, 45],
        [75, 90],
        [100, 30],
      ],
    };
    setCurves((prev) => {
      const copy = [...prev];
      copy[activeGearIdx] = starter;
      return copy;
    });
    setCurveSyncLabel(`已同步至槽位 ${activeGearIdx + 1}`);
    pokeLed();
    sendCmd({ cmd: 'curve', slot: activeGearIdx + 1, data: starter });
  };

  const handleUpdateCurveDraft = (next: CustomCurveSlot) => {
    setCurves((prev) => {
      const copy = [...prev];
      copy[activeGearIdx] = next;
      return copy;
    });
    setCurveSyncLabel(null);
    pokeLed();
  };

  const handleSaveCurve = () => {
    const cur = curves[activeGearIdx];
    if (!cur) return;
    setCurveSyncLabel(`已同步至槽位 ${activeGearIdx + 1}`);
    pokeLed();
    sendCmd({ cmd: 'curve', slot: activeGearIdx + 1, data: cur });
  };

  const handleClearCurve = () => {
    setCurves((prev) => {
      const copy = [...prev];
      copy[activeGearIdx] = null;
      return copy;
    });
    setCurveSyncLabel(null);
    pokeLed();
    sendCmd({ cmd: 'curve', slot: activeGearIdx + 1, data: null });
  };

  const handleToggleCountdown = () => {
    if (state.cd[0] > 0) {
      setState((prev) => ({ ...prev, cd: [0, prev.cd[1]] }));
      sendCmd({ cmd: 'cd', sec: 0 });
    } else {
      let totalSec = cdHour * 3600 + cdMin * 60;
      if (totalSec === 0) {
        totalSec = 1800;
        setCdMin(30);
      }
      const act: 0 | 1 = state.on === 1 ? 0 : 1;
      setState((prev) => ({ ...prev, cd: [totalSec, act] }));
      sendCmd({ cmd: 'cd', sec: totalSec });
    }
    pokeLed();
  };

  const handleSaveSchedule = (item: ScheduleItem) => {
    setScheds((prev) => {
      const idx = prev.findIndex((s) => s.id === item.id);
      if (idx >= 0) {
        const copy = [...prev];
        copy[idx] = item;
        return copy;
      }
      return prev.length < 8 ? [...prev, item] : prev;
    });
    setModalOpen(false);
    setEditingSched(null);
    pokeLed();
    sendCmd({ cmd: 'sched_put', item });
  };

  const handleDeleteSchedule = (id: number) => {
    setScheds((prev) => prev.filter((s) => s.id !== id));
    setModalOpen(false);
    setEditingSched(null);
    sendCmd({ cmd: 'sched_del', id });
  };

  const handleToggleSchedule = (id: number, nextEn: 0 | 1) => {
    setScheds((prev) => prev.map((s) => (s.id === id ? { ...s, en: nextEn } : s)));
    pokeLed();
    sendCmd({ cmd: 'sched_en', id, en: nextEn });
  };

  const handleToggleCalibration = () => {
    if (calStatus.st === 'run') {
      setCalStatus((prev) => ({ ...prev, st: 'cancel' }));
      sendCmd({ cmd: 'cal', act: 'cancel' });
    } else {
      setCalStatus({ st: 'run', step: 1, tot: 10, pwm: 0, rpm: 0 });
      sendCmd({ cmd: 'cal', act: 'start' });
    }
  };

  const handleToggleStandbyBle = () => {
    const next: 0 | 1 = state.standbyBle === 1 ? 0 : 1;
    setState((prev) => ({ ...prev, standbyBle: next }));
    sendCmd({ cmd: 'sys', standbyBle: next });
  };

  const handleSaveBleName = () => {
    const trimmed = nameDraft.trim().slice(0, 18) || 'SmartFan';
    setNameDraft(trimmed);
    setState((prev) => ({ ...prev, name: trimmed }));
    setNameSavedTip(true);
    window.setTimeout(() => setNameSavedTip(false), 1800);
    sendCmd({ cmd: 'sys', name: trimmed });
  };

  const handleToggleStopCut = () => {
    const next: 0 | 1 = state.fan.stopCut === 1 ? 0 : 1;
    setState((prev) => ({ ...prev, fan: { ...prev.fan, stopCut: next } }));
    pokeLed();
    sendCmd({ cmd: 'fan', stopCut: next });
  };

  const handleReset = () => {
    if (!resetArm) {
      setResetArm(true);
      if (resetTimerRef.current !== null) window.clearTimeout(resetTimerRef.current);
      resetTimerRef.current = window.setTimeout(() => setResetArm(false), 3000);
      return;
    }
    setResetArm(false);
    const fresh = makeDefaultState();
    fresh.on = 0;
    setState((prev) => ({ ...fresh, rtcSync: prev.rtcSync, timeOk: prev.timeOk }));
    setCurves([null, null, null, null]);
    setScheds([]);
    setNameDraft('SmartFan');
    setCurveSyncLabel(null);
    sendCmd({ cmd: 'sys', reset: 1 });
  };

  const activeRun = state.on === 1 && effectiveOut > 0;
  const cdActionWord = state.on === 1 ? '关机' : '开机';
  const ledOffClass =
    state.on !== 1 ? ' instant-off' : state.ledMode === 'sleep' && !ledAwake ? (ledFading ? ' fading-out' : ' instant-off') : '';

  return (
    <div className="viewport-shell">
      <div className="app-shell" style={appVars}>
        {/* 顶部连接栏 */}
        <div className="card topbar-card">
          <div className="topbar">
            <div className="brand">
              <div className="brand-title">{state.name || 'SmartFan'}</div>
              <div className="brand-sub">
                <span className={`dot${connected ? '' : ' offline'}`} />
                <span>{connected ? '已连接' : '未连接'}</span>
              </div>
            </div>
            <button
              type="button"
              className={`pill-action${connected ? ' primary' : ' connect-cta'}`}
              disabled={connecting}
              onClick={handleConnectToggle}
            >
              {connecting ? '连接中…' : connected ? '断开连接' : '连接设备'}
            </button>
          </div>

          {banner ? (
            <div className={`hint-banner${banner.kind === 'error' ? ' error' : ''}`}>
              <span>{banner.text}</span>
              <button type="button" className="hint-close" onClick={() => setBanner(null)} aria-label="关闭提示">
                ×
              </button>
            </div>
          ) : null}
        </div>

        {/* 设备控制主体（未连接时整体置灰不可点击） */}
        <div className={`device-body${connected ? '' : ' offline'}`} aria-disabled={!connected}>
          {/* 常驻实时状态与总电源卡 */}
          <div className="card">
            <div
              className={`hero${activeRun ? '' : ' paused'}`}
              style={
                activeRun
                  ? ({ '--spin-dur': `${Math.max(0.45, 2.4 - effectiveOut * 0.018)}s` } as React.CSSProperties)
                  : undefined
              }
            >
              <div className="ring-wrap">
                <div
                  className="ring"
                  style={
                    {
                      '--pct-deg': `${activeRun ? Math.round(effectiveOut * 3.6) : 0}deg`,
                    } as React.CSSProperties
                  }
                >
                  <div className="ring-inner">
                    <Fan className="fan-svg" strokeWidth={2.2} />
                  </div>
                </div>
                <div className="metrics">
                  <div className="rpm-row">
                    <span className="rpm-val">{effectiveRpm}</span>
                    <span className="rpm-unit">RPM</span>
                    {connected && tele.stall === 1 && state.on === 1 ? (
                      <span className="stall-pill">堵转</span>
                    ) : null}
                  </div>
                  <div className="meta-row">
                    <button type="button" className="mini-pill led-pill-btn" onClick={handleToggleLed}>
                      <span className="led-bead-wrap">
                        <span className="led-bead-ring" />
                        <span className={`led-bead-fill${ledOffClass}`} />
                      </span>
                      <span>{state.ledMode === 'sleep' ? '灯光 · 睡眠' : '灯光 · 常亮'}</span>
                    </button>
                    {nearestText ? <span className="mini-pill">{nearestText}</span> : null}
                  </div>
                </div>
              </div>
              <button
                type="button"
                className={`pwr-btn${state.on === 1 ? '' : ' off'}`}
                onClick={handleTogglePower}
                aria-label="电源开关"
              >
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round">
                  <path d="M12 3v9" />
                  <path d="M18.36 6.64a9 9 0 1 1-12.73 0" />
                </svg>
              </button>
            </div>
          </div>

          {/* Tab 内容区 */}
          <div className="panel-area">
            {activeTab === 0 ? (
              <div className="tab-pane">
                <div className="card">
                  <div className="sec-title">
                    <span>运行模式</span>
                  </div>
                  <div className="mode-grid">
                    {([0, 1, 2, 3] as FanModeId[]).map((mId) => (
                      <button
                        key={mId}
                        type="button"
                        className={`mode-item${activeMode === mId ? ' active' : ''}`}
                        onClick={() => handleSelectMode(mId)}
                      >
                        <div className="mode-name">
                          <span>{MODE_THEMES[mId].name}</span>
                          <span className="mode-badge">
                            {mId < 3 ? '4 档' : `${filledSlotCount}/4`}
                          </span>
                        </div>
                      </button>
                    ))}
                  </div>
                </div>

                <div className="card">
                  <div className="sec-title">
                    <span>{activeMode < 3 ? '档位选择' : '曲线槽位'}</span>
                    <span>
                      {activeMode < 3
                        ? isStepless
                          ? '无级'
                          : `${activeGearIdx + 1} 档`
                        : activeSlotCurve
                          ? `循环周期 ${activeSlotCurve.per} 秒`
                          : '空槽位'}
                    </span>
                  </div>

                  <div className="seg-row">
                    {[0, 1, 2, 3].map((idx) => {
                      const isAct = activeMode === 3 ? idx === activeGearIdx : !isStepless && idx === activeGearIdx;
                      const isEmptyCustom = activeMode === 3 && !curves[idx];
                      return (
                        <button
                          key={idx}
                          type="button"
                          className={`seg-btn${isAct ? ' active' : ''}`}
                          onClick={() => handleSelectGear(idx + 1)}
                        >
                          <span>{activeMode < 3 ? `${idx + 1} 档` : `槽位 ${idx + 1}`}</span>
                          <span
                            className={`sat-dot${isEmptyCustom ? ' empty' : ''}`}
                            style={isEmptyCustom ? undefined : { background: ledHsl(activeMode, GEAR_SATS[idx]) }}
                          />
                        </button>
                      );
                    })}
                  </div>

                  {activeMode !== 3 ? (
                    <>
                      <div className="ctrl-row">
                        <div className="ctrl-head">
                          <span>无级调节</span>
                          <span className="ctrl-val">{state.speeds[activeMode]}%</span>
                        </div>
                        <input
                          type="range"
                          min={1}
                          max={100}
                          value={state.speeds[activeMode]}
                          onChange={(e) => handleSpeedSlide(Number(e.target.value))}
                        />
                      </div>

                      {activeMode === 1 ? (
                        <div className="ctrl-row">
                          <div className="ctrl-head">
                            <span>往复周期</span>
                            <span className="ctrl-val">{state.oscPer} 秒</span>
                          </div>
                          <input
                            type="range"
                            min={3}
                            max={12}
                            step={1}
                            value={state.oscPer}
                            onChange={(e) => handleOscSlide(Number(e.target.value))}
                          />
                        </div>
                      ) : null}
                    </>
                  ) : activeSlotCurve ? (
                    <CurveCanvas
                      slotNum={activeGearIdx + 1}
                      curve={activeSlotCurve}
                      syncedLabel={curveSyncLabel ?? undefined}
                      onChange={handleUpdateCurveDraft}
                      onSave={handleSaveCurve}
                      onClear={handleClearCurve}
                    />
                  ) : (
                    <div className="empty-slot">
                      <div className="empty-slot-title">槽位 {activeGearIdx + 1} 未设置曲线</div>
                      <div className="empty-slot-sub">全部槽位为空时，机身按键将自动跳过自定义模式</div>
                      <button type="button" className="pill-action primary" style={{ marginTop: 4 }} onClick={handleCreateCurve}>
                        新建风速曲线
                      </button>
                    </div>
                  )}
                </div>
              </div>
            ) : null}

            {activeTab === 1 ? (
              <div className="tab-pane">
                <div className="card">
                  <div className="sec-title">
                    <span>倒计时</span>
                    <span style={state.cd[0] > 0 ? { color: 'var(--mode-accent)', fontFamily: 'var(--font-mono)' } : undefined}>
                      {state.cd[0] > 0
                        ? `${formatCountdownClock(state.cd[0])} 后${state.cd[1] === 1 ? '开机' : '关机'}`
                        : '未开启'}
                    </span>
                  </div>
                  <div className="wheel-box tall">
                    <div className="wheel-highlight" />
                    <WheelPicker options={HOURS_24_OPTIONS} selectedIndex={cdHour} onChange={setCdHour} ariaLabel="倒计时小时" />
                    <WheelPicker options={MINS_60_OPTIONS} selectedIndex={cdMin} onChange={setCdMin} ariaLabel="倒计时分钟" />
                  </div>
                  <button
                    type="button"
                    className={`btn-block full${state.cd[0] > 0 ? ' danger' : ' subtle-primary'}`}
                    onClick={handleToggleCountdown}
                  >
                    {state.cd[0] > 0 ? '取消倒计时' : `开启倒计时${cdActionWord}`}
                  </button>
                </div>

                <div className="card">
                  <div className="sec-title" style={{ marginBottom: 8 }}>
                    <span>定时</span>
                    <button
                      type="button"
                      className="add-icon-btn"
                      onClick={() => {
                        setEditingSched(null);
                        setModalOpen(true);
                      }}
                      aria-label="添加定时"
                    >
                      +
                    </button>
                  </div>

                  {connected && clockWarning ? (
                    <div className="hint-banner clock-warning" role="status">
                      <span>{clockWarning}</span>
                      <button
                        type="button"
                        className="pill-action"
                        disabled={clockSync === 'pending'}
                        onClick={() => sendCmd(makeTimeCommand())}
                      >
                        {clockSync === 'pending' ? '校时中…' : '重新校时'}
                      </button>
                    </div>
                  ) : null}

                  {scheds.length === 0 ? (
                    <div className="sched-empty">暂无定时任务，点击右上角 + 添加</div>
                  ) : (
                    <div className="sched-list">
                      {scheds.map((item) => (
                        <div key={item.id} className={`sched-row${item.en === 1 ? '' : ' disabled'}`}>
                          <div
                            className="sched-main"
                            onClick={() => {
                              setEditingSched(item);
                              setModalOpen(true);
                            }}
                          >
                            {item.t === 0 ? (
                              <>
                                <div className="sched-title">
                                  <span>{fmtHM(item.hm[0], item.hm[1])}</span>
                                  <span className="action-txt">{item.act === 1 ? '开启' : '关闭'}</span>
                                  <span className="sched-tag">单次</span>
                                </div>
                                <div className="sched-sub">{formatDaysMask(item.days)}</div>
                              </>
                            ) : (
                              <>
                                <div className="sched-title">
                                  <span>{fmtWindow(item.st[0], item.st[1], item.ed[0], item.ed[1])}</span>
                                  <span className="sched-tag cycle">循环</span>
                                </div>
                                <div className="sched-sub">
                                  开启 {formatDurationSeconds(item.onS)} · 关闭 {formatDurationSeconds(item.offS)} ·{' '}
                                  {formatDaysMask(item.days)}
                                </div>
                              </>
                            )}
                          </div>
                          <button
                            type="button"
                            className={`toggle${item.en === 1 ? ' on' : ''}`}
                            aria-label="开关定时"
                            onClick={() => handleToggleSchedule(item.id, item.en === 1 ? 0 : 1)}
                          />
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ) : null}

            {activeTab === 2 ? (
              <div className="tab-pane">
                {/* 最上方：风扇自动标定 */}
                <div className="card">
                  <div className="sec-title">
                    <span>风扇自动标定</span>
                    <span>
                      {calStatus.st === 'idle'
                        ? '未运行'
                        : calStatus.st === 'run'
                          ? `标定中 ${calStatus.step}/${calStatus.tot}`
                          : calStatus.st === 'done'
                            ? '标定完成'
                            : calStatus.st === 'cancel'
                              ? '已取消'
                              : '标定失败'}
                    </span>
                  </div>
                  <div className="cal-desc">
                    {calStatus.st === 'run'
                      ? `正在测试 ${calStatus.pwm}% 占空比 · 实测转速 ${calStatus.rpm} RPM`
                      : calStatus.st === 'done'
                        ? `已保存标定结果：${calStatus.stopCut === 1 ? '停转需断电' : '支持 0% 停转'}，最低起转 ${calStatus.minPwm ?? state.fan.minPwm}%，最高转速 ${calStatus.maxRpm ?? state.fan.maxRpm} RPM。`
                        : calStatus.st === 'err'
                          ? calStatus.msg || '未检测到转速信号，请确认 12V 与 4 线风扇已接好。'
                          : '更换 4 线风扇后，可自动检测最低起转占空比、0% 停转能力与转速曲线并保存至主控。'}
                  </div>
                  {calStatus.st === 'run' ? (
                    <div className="progress-track">
                      <div
                        className="progress-bar"
                        style={{ width: `${Math.round((calStatus.step / Math.max(1, calStatus.tot)) * 100)}%` }}
                      />
                    </div>
                  ) : null}
                  <button type="button" className="btn-block primary full" onClick={handleToggleCalibration}>
                    {calStatus.st === 'run' ? '取消标定' : calStatus.st === 'done' ? '重新自动标定' : '开始自动标定'}
                  </button>
                </div>

                {/* 下方设置卡：待机蓝牙 -> 蓝牙改名 -> 停转断电 -> 恢复出厂设置 */}
                <div className="card">
                  <div className="switch-row">
                    <div>
                      <div className="sw-label">关机待机时保持蓝牙可连</div>
                      <div className="sw-sub">UPS 常供电下手机随时可直连开机；关闭则极致省电</div>
                    </div>
                    <button
                      type="button"
                      className={`toggle${state.standbyBle === 1 ? ' on' : ''}`}
                      aria-label="关机待机时保持蓝牙可连"
                      onClick={handleToggleStandbyBle}
                    />
                  </div>

                  <div className="switch-row">
                    <div>
                      <div className="sw-label">蓝牙广播名称</div>
                      <div className="sw-sub">{nameSavedTip ? '已保存，断开后下次广播生效' : '修改后下次广播生效'}</div>
                    </div>
                    <div className="name-edit-wrap">
                      <input
                        type="text"
                        className="text-input"
                        value={nameDraft}
                        maxLength={18}
                        onChange={(e) => setNameDraft(e.target.value)}
                      />
                      <button
                        type="button"
                        className="pill-action primary"
                        style={{ padding: '6px 11px' }}
                        onClick={handleSaveBleName}
                      >
                        保存
                      </button>
                    </div>
                  </div>

                  <div className="switch-row">
                    <div>
                      <div className="sw-label">停转断电</div>
                      <div className="sw-sub">
                        {state.fan.stopCut === 1
                          ? '通过切断 12V 电源控制停转'
                          : '通过输出 0% PWM 控制停转'}
                      </div>
                    </div>
                    <button
                      type="button"
                      className={`toggle${state.fan.stopCut === 1 ? ' on' : ''}`}
                      aria-label="停转断电"
                      onClick={handleToggleStopCut}
                    />
                  </div>

                  <div className="switch-row">
                    <div>
                      <div className="sw-label">恢复出厂设置</div>
                      <div className="sw-sub">清空自定义曲线并恢复默认档位与定时设置</div>
                    </div>
                    <button
                      type="button"
                      className="pill-action"
                      style={{ color: 'var(--destructive)' }}
                      onClick={handleReset}
                    >
                      {resetArm ? '确认重置' : '重置'}
                    </button>
                  </div>
                </div>
              </div>
            ) : null}
          </div>

          {/* 底部 3 栏导航（吸附屏幕下端） */}
          <div className="tabbar-dock">
            <div className="card tabbar">
              <button
                type="button"
                className={`tab-btn${activeTab === 0 ? ' active' : ''}`}
                onClick={() => setActiveTab(0)}
              >
                <Wind size={18} strokeWidth={2} />
                <span>风速</span>
              </button>
              <button
                type="button"
                className={`tab-btn${activeTab === 1 ? ' active' : ''}`}
                onClick={() => setActiveTab(1)}
              >
                <Clock size={18} strokeWidth={2} />
                <span>定时</span>
              </button>
              <button
                type="button"
                className={`tab-btn${activeTab === 2 ? ' active' : ''}`}
                onClick={() => setActiveTab(2)}
              >
                <Settings size={18} strokeWidth={2} />
                <span>设置</span>
              </button>
            </div>
          </div>
        </div>

        <ScheduleModal
          open={modalOpen}
          editingItem={editingSched}
          onClose={() => {
            setModalOpen(false);
            setEditingSched(null);
          }}
          onSave={handleSaveSchedule}
          onDelete={handleDeleteSchedule}
        />
      </div>
    </div>
  );
}

export default App;

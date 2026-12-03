import type { RtcStatus, TimerConfig } from '../types/fan';

interface TimerPanelProps {
  rtc: RtcStatus;
  timer: TimerConfig;
  onUpdateTimer: (next: TimerConfig) => void;
}

export function TimerPanel({ rtc, timer, onUpdateTimer }: TimerPanelProps) {
  return (
    <section>
      <h2>RTC 定时唤醒与待机策略 (待实现)</h2>
      <p>
        时钟源: {rtc.ext ? '外置 DS3231/DS3232 (纽扣电池)' : 'RP2040 内置 RTC'} ·
        校时: {rtc.synced ? '已同步' : '未校时'}
        {rtc.temp !== null ? ` · 环境温度: ${rtc.temp.toFixed(1)}°C` : ''}
      </p>
      <p>
        倒计时关机: {timer.offMin} 分钟 · 定时唤醒: {timer.wakeMode} (
        {timer.wakeMode === 'clock' ? timer.wakeAt : `${timer.wakeMin} 分钟`})
      </p>
      <label>
        <input
          type="checkbox"
          checked={timer.standbyBle}
          onChange={(e) => onUpdateTimer({ ...timer, standbyBle: e.target.checked })}
        />
        待机期间保持低功耗蓝牙广播（默认开启，关闭可极限省电）
      </label>
      {/* TODO: Implement countdown off picker, wake alarm schedule, and auto phone time sync */}
    </section>
  );
}

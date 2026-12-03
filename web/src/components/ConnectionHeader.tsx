import type { FanTelemetry } from '../types/fan';

interface ConnectionHeaderProps {
  deviceName: string;
  connected: boolean;
  telemetry: FanTelemetry;
  onConnect: () => void;
}

export function ConnectionHeader({
  deviceName,
  connected,
  telemetry,
  onConnect,
}: ConnectionHeaderProps) {
  return (
    <header>
      <div>
        <h1>{deviceName}</h1>
        <span>{connected ? 'BLE 已连接' : '未连接 (骨架预览)'}</span>
      </div>
      <div>
        <span>逻辑风量: {telemetry.out}%</span>
        <span>硬件 PWM: {telemetry.pwm}%</span>
        <span>实测转速: {telemetry.rpm} RPM</span>
        {telemetry.stall && <strong>风扇堵转告警</strong>}
      </div>
      <button type="button" onClick={onConnect}>
        {connected ? '断开连接' : '连接蓝牙风扇'}
      </button>
    </header>
  );
}

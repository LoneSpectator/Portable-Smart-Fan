import type { CalibrationStatus, FanProfile } from '../types/fan';

interface FanProfilePanelProps {
  profile: FanProfile;
  calibration: CalibrationStatus;
  onStartCalibration: () => void;
}

export function FanProfilePanel({
  profile,
  calibration,
  onStartCalibration,
}: FanProfilePanelProps) {
  return (
    <section>
      <h2>风扇档案与一键自动标定 (待实现)</h2>
      <p>
        当前预设: {profile.preset} · 有效区间: {profile.minPwm}% ~ {profile.maxPwm}% ·
        停转策略: {profile.zeroStop === 'pwm0' ? '0% PWM 停转' : 'MOSFET 断电停转'}
      </p>
      <p>
        标定状态: {calibration.state} ({calibration.step}/{calibration.total})
      </p>
      <button type="button" onClick={onStartCalibration}>
        一键自动标定风扇 (TACH)
      </button>
      {/* TODO: Implement fan preset selector, minPwm/maxPwm sliders, and live RPM curve wizard */}
    </section>
  );
}

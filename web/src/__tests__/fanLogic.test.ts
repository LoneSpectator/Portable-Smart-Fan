import { describe, expect, it } from 'vitest';
import { JsonLineAssembler, chunkUtf8Bytes } from '../services/bleClient';
import type { OnceSchedule } from '../types/fan';
import {
  DUR_OPTIONS,
  computeNearestAction,
  daysToMask,
  formatDaysMask,
  formatNearestAction,
  getTimerStatus,
  maskToDays,
  secondsToDurIndex,
} from '../utils/timerUtils';

describe('BLE chunking and line reassembly', () => {
  it('splits UTF-8 payloads into <= 20-byte chunks safely', () => {
    const text = '{"cmd":"sys","name":"智能风扇-SmartFan"}\n';
    const chunks = chunkUtf8Bytes(text, 20);
    expect(chunks.length).toBeGreaterThan(1);
    for (const c of chunks) {
      expect(c.byteLength).toBeLessThanOrEqual(20);
    }
    const merged = new Uint8Array(chunks.reduce((sum, c) => sum + c.byteLength, 0));
    let off = 0;
    for (const c of chunks) {
      merged.set(c, off);
      off += c.byteLength;
    }
    expect(new TextDecoder().decode(merged)).toBe(text);
  });

  it('reassembles split Notify frames and filters AT lines', () => {
    const asm = new JsonLineAssembler();
    const enc = new TextEncoder();
    expect(asm.push(enc.encode('OK\r\nER+7\r\n{"t":"st'))).toEqual([]);
    expect(asm.push(enc.encode('ate","on":1}\nTM+SmartFan\r\n'))).toEqual(['{"t":"state","on":1}']);
  });
});

describe('Timer durations and schedule formatting', () => {
  it('shows only the countdown when clock loss invalidates cached and local schedules', () => {
    const now = new Date(2027, 0, 1, 8, 0);
    const task: OnceSchedule = { id: 1, en: 1, t: 0, act: 0, hm: [8, 1], days: 0 };
    const paused = getTimerStatus({ rtcSync: 0, cd: [120, 1] }, [], [60, 0], now);
    expect(paused.clockWarning).toMatch(/定时已暂停.*倒计时不受影响/);
    expect(paused.nearestText).toBe('2m 后开机');
    expect(getTimerStatus({ rtcSync: 0, cd: [0, 1] }, [task], null, now).nearestText).toBeNull();
  });

  it('honors an explicit null action and only estimates for missing legacy telemetry', () => {
    const now = new Date(2027, 0, 1, 8, 0);
    const task: OnceSchedule = { id: 1, en: 1, t: 0, act: 0, hm: [8, 1], days: 0 };
    expect(getTimerStatus({ rtcSync: 1, cd: [0, 0] }, [task], null, now).nearestText).toBeNull();
    expect(getTimerStatus({ rtcSync: 0, cd: [120, 1] }, [task], null, now).nearestText).toBeNull();
    expect(getTimerStatus({ cd: [0, 0] }, [task], undefined, now).nearestText).toBe('1m 后关机');
    const unconfirmed = getTimerStatus({ rtcSync: 1, cd: [0, 0] }, [task], undefined, now, 'timeout');
    expect(unconfirmed.clockWarning).toMatch(/未收到校时确认/);
    expect(unconfirmed.clockWarning).not.toMatch(/暂停/);
    expect(unconfirmed.nearestText).toBeNull();
    const paused = getTimerStatus({ rtcSync: 0, cd: [120, 1] }, [task], [60, 0], now, 'timeout');
    expect(paused.clockWarning).toMatch(/未收到校时确认.*暂停/);
    expect(paused.nearestText).toBe('2m 后开机');
  });

  it('distinguishes a rejected sync from clock loss and supports older firmware', () => {
    const now = new Date(2027, 0, 1, 8, 0);
    const rejected = getTimerStatus({ rtcSync: 1, timeOk: 0, cd: [0, 0] }, [], [60, 0], now);
    expect(rejected.clockWarning).toMatch(/上次校时失败/);
    expect(rejected.clockWarning).not.toMatch(/暂停/);
    expect(rejected.nearestText).toBe('1m 后关机');
    expect(getTimerStatus({ rtcSync: 1, timeOk: 1, cd: [0, 0] }, [], null, now).clockWarning).toBeNull();
    expect(getTimerStatus({ rtcSync: 1, cd: [0, 0] }, [], null, now).clockWarning).toBeNull();
    expect(getTimerStatus({ cd: [0, 0] }, [], [60, 0], now).nearestText).toBe('1m 后关机');
  });

  it('builds exact DUR_OPTIONS (0-59s, 1-59m, 1h..23h45m every 15m)', () => {
    expect(DUR_OPTIONS.length).toBe(211);
    expect(DUR_OPTIONS[0]).toEqual({ value: 0, label: '0 秒' });
    expect(DUR_OPTIONS[59]).toEqual({ value: 59, label: '59 秒' });
    expect(DUR_OPTIONS[60]).toEqual({ value: 60, label: '1 分钟' });
    expect(DUR_OPTIONS[118]).toEqual({ value: 59 * 60, label: '59 分钟' });
    expect(DUR_OPTIONS[119]).toEqual({ value: 3600, label: '1 小时' });
    expect(DUR_OPTIONS[120]).toEqual({ value: 4500, label: '1 小时 15 分' });
    expect(DUR_OPTIONS[DUR_OPTIONS.length - 1]).toEqual({
      value: (23 * 60 + 45) * 60,
      label: '23 小时 45 分',
    });
    expect(secondsToDurIndex(300)).toBe(64);
  });

  it('converts and formats weekday bitmasks', () => {
    expect(formatDaysMask(0)).toBe('执行一次');
    expect(formatDaysMask(127)).toBe('每天');
    expect(formatDaysMask(daysToMask([0, 1, 2, 3, 4]))).toBe('周一至周五');
    expect(maskToDays(daysToMask([5, 6]))).toEqual([5, 6]);
    expect(formatDaysMask(daysToMask([5, 6]))).toBe('周六、周日');
  });

  it('computes nearest upcoming action across countdown and schedules', () => {
    const now = new Date(2026, 11, 22, 10, 0, 0); // Tuesday 10:00:00
    expect(computeNearestAction([0, 0], [], now)).toBeNull();
    const nxt = computeNearestAction(
      [3600, 0],
      [{ id: 1, en: 1, t: 0, act: 1, hm: [10, 20], days: 0 }],
      now,
    );
    expect(nxt).toEqual([1200, 1]);
    expect(formatNearestAction(nxt)).toBe('20m 后开机');
  });
});

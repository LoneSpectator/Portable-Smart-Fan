import { afterEach, describe, expect, it, vi } from 'vitest';
import { BleFanClient } from '../services/bleClient';

// Default Waveshare RP2040-BLE profile. FFF2 is Read + Notify, never Write.
function characteristic(id: string, properties: Partial<BluetoothRemoteGATTCharacteristicProperties>) {
  const ch = Object.assign(new EventTarget(), {
    uuid: '0000' + id + '-0000-1000-8000-00805f9b34fb',
    properties: { notify: false, indicate: false, write: false, writeWithoutResponse: false, ...properties },
    startNotifications: vi.fn(async function (this: BluetoothRemoteGATTCharacteristic) { return this; }),
    stopNotifications: vi.fn(async function (this: BluetoothRemoteGATTCharacteristic) { return this; }),
    writeValueWithoutResponse: vi.fn(async (_bytes: Uint8Array) => {}),
    writeValueWithResponse: vi.fn(async (_bytes: Uint8Array) => {
      if (!properties.write) throw new Error('GATT operation failed for unknown reason.');
    }),
    emit(text: string) {
      Object.assign(ch, { value: new DataView(new TextEncoder().encode(text).buffer) });
      ch.dispatchEvent(new Event('characteristicvaluechanged'));
    },
  });
  return ch;
}

function setup() {
  const fff1 = characteristic('fff1', { notify: true, writeWithoutResponse: true });
  const fff2 = characteristic('fff2', { notify: true });
  const fff3 = characteristic('fff3', { writeWithoutResponse: true });
  const chars = [fff2, fff1, fff3];
  const gatt = {
    connected: false,
    async connect() {
      this.connected = true;
      return this;
    },
    disconnect: vi.fn(() => {
      gatt.connected = false;
      device.dispatchEvent(new Event('gattserverdisconnected'));
    }),
    getPrimaryService: vi.fn(async () => ({ getCharacteristics: async () => chars })),
  };
  const device = Object.assign(new EventTarget(), { name: 'SmartFan', gatt });
  vi.stubGlobal('navigator', { bluetooth: { requestDevice: async () => device } });
  const onFrame = vi.fn();
  const onDisconnect = vi.fn();
  const client = new BleFanClient({ onFrame, onDisconnect });
  const reply = async (bytes: Uint8Array) => {
    if (new TextDecoder().decode(bytes) === '{"cmd":"sync"}\n') {
      fff1.emit('{"t":"sta');
      fff1.emit('te","on":0,"m":0}\n');
    }
  };
  fff3.writeValueWithoutResponse.mockImplementation(reply);
  return { client, fff1, fff2, fff3, chars, gatt, onFrame, onDisconnect, reply };
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('RP2040-BLE connection', () => {
  it('subscribes to FFF1, then sends sync, time and controls to FFF3 without a response', async () => {
    const { client, fff1, fff2, fff3, gatt, onFrame } = setup();
    await expect(client.connect()).resolves.toBe('SmartFan');
    expect(gatt.getPrimaryService).toHaveBeenCalledWith(0xfff0);
    expect(fff1.startNotifications).toHaveBeenCalledBefore(fff3.writeValueWithoutResponse);
    expect(onFrame).toHaveBeenCalledWith('{"t":"state","on":0,"m":0}');
    await client.sendCommand({ cmd: 'pwr', on: 1 });
    const writes = fff3.writeValueWithoutResponse.mock.calls.map(([chunk]) => new TextDecoder().decode(chunk));
    expect(writes.join('').trim().split('\n').map((s) => JSON.parse(s).cmd)).toEqual(['sync', 'time', 'pwr']);
    expect(fff1.writeValueWithoutResponse).not.toHaveBeenCalled();
    expect(fff2.writeValueWithResponse).not.toHaveBeenCalled();
    expect(fff2.writeValueWithoutResponse).not.toHaveBeenCalled();
    await client.disconnect();
  });

  it('can use the dual-purpose FFF1 when FFF3 is not writable', async () => {
    const { client, fff1, fff3, reply } = setup();
    fff3.properties.writeWithoutResponse = false;
    fff1.writeValueWithoutResponse.mockImplementation(reply);
    await client.connect();
    expect(fff1.writeValueWithoutResponse).toHaveBeenCalled();
    expect(fff3.writeValueWithoutResponse).not.toHaveBeenCalled();
    await client.disconnect();
  });

  it('uses a write-with-response fallback only when the device advertises it', async () => {
    const { client, fff1, fff2, chars, reply } = setup();
    chars.pop();
    fff1.properties.writeWithoutResponse = false;
    fff2.properties.write = true;
    fff2.writeValueWithResponse.mockImplementation(reply);
    await client.connect();
    expect(fff2.writeValueWithResponse).toHaveBeenCalled();
    expect(fff2.writeValueWithoutResponse).not.toHaveBeenCalled();
    await client.disconnect();
  });

  it('rejects a read-only profile before writing and releases GATT', async () => {
    const { client, chars, fff2, gatt } = setup();
    chars.splice(1);
    await expect(client.connect()).rejects.toThrow(/可写/);
    expect(fff2.writeValueWithResponse).not.toHaveBeenCalled();
    expect(gatt.connected).toBe(false);
  });

  it('identifies a failed subscription and leaves no listeners behind on retry', async () => {
    const { client, fff1, gatt, onFrame, onDisconnect } = setup();
    fff1.startNotifications.mockRejectedValueOnce(new Error('GATT operation failed for unknown reason.'));
    await expect(client.connect()).rejects.toThrow(/通知.*FFF1.*GATT/);
    expect(gatt.connected).toBe(false);
    fff1.emit('{"t":"state"}\n');
    expect(onFrame).not.toHaveBeenCalled();
    expect(onDisconnect).not.toHaveBeenCalled();
    await client.connect();
    gatt.disconnect();
    expect(onDisconnect).toHaveBeenCalledTimes(1);
  });

  it('reports a write failure with its actual characteristic and cleans up', async () => {
    const { client, fff3, gatt } = setup();
    fff3.writeValueWithoutResponse.mockRejectedValueOnce(new Error('GATT operation failed for unknown reason.'));
    await expect(client.connect()).rejects.toThrow(/同步.*FFF3.*GATT/);
    expect(gatt.connected).toBe(false);
  });

  it('requires a state response from the MCU before time sync or enabling controls', async () => {
    vi.useFakeTimers();
    const { client, fff1, fff3, gatt } = setup();
    fff3.writeValueWithoutResponse.mockImplementation(async () => fff1.emit('{"t":"tele"}\n'));
    await Promise.all([expect(client.connect()).rejects.toThrow(/主控.*固件/), vi.runAllTimersAsync()]);
    expect(fff3.writeValueWithoutResponse).toHaveBeenCalledTimes(1);
    expect(gatt.connected).toBe(false);
  });

  it('fails immediately if the device disconnects during sync', async () => {
    const { client, fff3, gatt } = setup();
    fff3.writeValueWithoutResponse.mockImplementation(async () => gatt.disconnect());
    await expect(client.connect()).rejects.toThrow(/断开/);
    expect(fff3.writeValueWithoutResponse).toHaveBeenCalledTimes(1);
  });
});

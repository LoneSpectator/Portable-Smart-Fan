/**
 * Web Bluetooth Transparent UART Client (Waveshare RP2040-BLE 0xFFF0)
 * - Slices outbound UTF-8 JSON + "\n" into <=20-byte chunks for min-MTU compatibility
 * - Reassembles inbound Notify chunks into JSON lines while filtering WS-B01 AT replies
 */
import type { ClockSyncPhase } from '../types/fan';

export const BLE_SERVICE_FFF0 = 0xfff0;
export const BLE_CHAR_NOTIFY_UUID = '0000fff1-0000-1000-8000-00805f9b34fb';
export const BLE_CHAR_WRITE_UUID = '0000fff3-0000-1000-8000-00805f9b34fb';
const SYNC_TIMEOUT_MS = 4000;

const AT_PREFIXES = ['OK', 'ER+', 'TM+', 'TD+', 'TB+', 'TN+', 'T4+', 'TS+'];

const encoder = new TextEncoder();
let timeSeq = Date.now() % 65535;

/** Local calendar time, Monday = 0 as on the fan. */
export function makeTimeCommand(now = new Date()) {
  // Keep retries and new connections distinct from late UART replies.
  timeSeq = (timeSeq % 65535) + 1;
  return {
    cmd: 'time',
    seq: timeSeq,
    dt: [
      now.getFullYear(),
      now.getMonth() + 1,
      now.getDate(),
      (now.getDay() + 6) % 7,
      now.getHours(),
      now.getMinutes(),
      now.getSeconds(),
    ],
  };
}

/** Split a string into <= maxBytes UTF-8 Uint8Array slices (safe for multi-byte chars). */
export function chunkUtf8Bytes(text: string, maxBytes = 20): Uint8Array[] {
  const bytes = encoder.encode(text);
  const chunks: Uint8Array[] = [];
  for (let i = 0; i < bytes.length; i += maxBytes) {
    chunks.push(bytes.slice(i, i + maxBytes));
  }
  return chunks;
}

/** Stateful newline-delimited JSON line reassembler ignoring WS-B01 AT chatter. */
export class JsonLineAssembler {
  private buffer = '';
  private decoder = new TextDecoder('utf-8');

  push(chunk: Uint8Array): string[] {
    this.buffer += this.decoder.decode(chunk, { stream: true });
    if (this.buffer.length > 4096) {
      this.buffer = '';
      return [];
    }
    const frames: string[] = [];
    while (true) {
      const idx = this.buffer.indexOf('\n');
      if (idx < 0) break;
      const line = this.buffer.slice(0, idx).trim();
      this.buffer = this.buffer.slice(idx + 1);
      if (!line) continue;
      if (AT_PREFIXES.some((p) => line.startsWith(p))) continue;
      if (!line.startsWith('{')) continue;
      frames.push(line);
    }
    return frames;
  }

  reset(): void {
    this.buffer = '';
    this.decoder.decode();
  }
}

export interface BleFanCallbacks {
  onFrame: (rawJsonLine: string) => void;
  onDisconnect: () => void;
  onClockSync?: (phase: ClockSyncPhase) => void;
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export class BleFanClient {
  private device: BluetoothDevice | null = null;
  private notifyChar: BluetoothRemoteGATTCharacteristic | null = null;
  private writeChar: BluetoothRemoteGATTCharacteristic | null = null;
  private callbacks: BleFanCallbacks;
  private assembler = new JsonLineAssembler();
  private writeQueue: Promise<void> = Promise.resolve();
  private pendingSync?: { resolve: () => void; reject: (error: Error) => void };
  private pendingTime?: { seq: number; timer: ReturnType<typeof setTimeout>; sawState: boolean };
  private legacyTelemetry = false;
  private boundNotify = (ev: Event) => this.handleNotification(ev);
  private boundDisconnect = () => this.handleDisconnect();

  constructor(callbacks: BleFanCallbacks) {
    this.callbacks = callbacks;
  }

  static isSupported(): boolean {
    return typeof navigator !== 'undefined' && Boolean(navigator.bluetooth);
  }

  private handleNotification(ev: Event): void {
    const ch = ev.target as BluetoothRemoteGATTCharacteristic;
    if (ch !== this.notifyChar || !ch.value) return;
    const view = new Uint8Array(ch.value.buffer, ch.value.byteOffset, ch.value.byteLength);
    for (const line of this.assembler.push(view)) {
      let frame: Record<string, unknown>;
      try {
        frame = JSON.parse(line);
      } catch {
        continue;
      }
      if (frame?.t === 'state') {
        if (frame.timeOk !== undefined || frame.seq !== undefined) {
          // A stale time reply contains a full snapshot. Discard the entire frame.
          if (
            !this.pendingTime ||
            frame.seq !== this.pendingTime.seq ||
            (frame.timeOk !== 0 && frame.timeOk !== 1)
          ) continue;
          this.finishClockSync('idle');
        } else if (this.pendingTime && (frame.rtcSync === 0 || frame.rtcSync === 1)) {
          this.pendingTime.sawState = true;
        }
        this.pendingSync?.resolve();
      } else if (frame?.t === 'tele') {
        this.legacyTelemetry = frame.rtcSync === undefined;
      }
      // Old boards answer time with a plain state and omit rtcSync from telemetry.
      if (this.pendingTime?.sawState && this.legacyTelemetry) {
        this.finishClockSync('idle');
      }
      this.callbacks.onFrame(line);
    }
  }

  private watchClockSync(seq: number): void {
    if (this.pendingTime) clearTimeout(this.pendingTime.timer);
    const timer = setTimeout(() => {
      if (this.pendingTime?.seq === seq) this.finishClockSync('timeout');
    }, SYNC_TIMEOUT_MS);
    this.pendingTime = { seq, timer, sawState: false };
    this.callbacks.onClockSync?.('pending');
  }

  private finishClockSync(phase: 'idle' | 'timeout'): void {
    if (!this.pendingTime) return;
    clearTimeout(this.pendingTime.timer);
    this.pendingTime = undefined;
    this.callbacks.onClockSync?.(phase);
  }

  private handleDisconnect(): void {
    this.clearConnection();
    this.callbacks.onDisconnect();
  }

  private clearConnection(): void {
    this.notifyChar?.removeEventListener('characteristicvaluechanged', this.boundNotify);
    this.device?.removeEventListener('gattserverdisconnected', this.boundDisconnect);
    this.pendingSync?.reject(new Error('蓝牙连接已断开'));
    this.finishClockSync('idle');
    this.legacyTelemetry = false;
    this.device = null;
    this.notifyChar = null;
    this.writeChar = null;
    this.assembler.reset();
  }

  private async syncState(): Promise<void> {
    // A successful Write Without Response only confirms queuing on the phone.
    // Arm the listener before sending so a fast UART reply cannot be lost.
    const state = new Promise<void>((resolve, reject) => {
      this.pendingSync = { resolve, reject };
    });
    const timer = setTimeout(() => {
      this.pendingSync?.reject(new Error('主控未返回状态，请检查主控固件是否已更新并正常运行'));
    }, SYNC_TIMEOUT_MS);
    try {
      await Promise.all([this.sendCommand({ cmd: 'sync' }), state]);
    } finally {
      clearTimeout(timer);
      this.pendingSync = undefined;
    }
  }

  async connect(): Promise<string> {
    if (!BleFanClient.isSupported() || !navigator.bluetooth) {
      throw new Error('当前浏览器不支持 Web Bluetooth，请使用 Chrome / Edge / Bluefy 并通过 HTTPS 访问');
    }

    const device = await navigator.bluetooth.requestDevice({
      filters: [
        { services: [BLE_SERVICE_FFF0] },
        { namePrefix: 'SmartFan' },
        { namePrefix: 'BLE-Waveshare' },
      ],
      optionalServices: [BLE_SERVICE_FFF0],
    });

    this.device = device;
    device.addEventListener('gattserverdisconnected', this.boundDisconnect);

    let step = '连接蓝牙设备';
    try {
      const server = await device.gatt?.connect();
      if (!server) throw new Error('设备不支持 GATT');
      step = '查找服务 FFF0';
      const service = await server.getPrimaryService(BLE_SERVICE_FFF0);
      step = '查找蓝牙收发通道';
      const chars = await service.getCharacteristics();
      // WS-B01: FFF1 is bidirectional, FFF2 is Read + Notify, FFF3 is dedicated TX from the phone.
      const notifiable = chars.filter((c) => c.properties.notify || c.properties.indicate);
      const writable = chars.filter((c) => c.properties.writeWithoutResponse || c.properties.write);
      const notify = notifiable.find((c) => c.uuid.toLowerCase() === BLE_CHAR_NOTIFY_UUID) ?? notifiable[0];
      const write = writable.find((c) => c.uuid.toLowerCase() === BLE_CHAR_WRITE_UUID) ?? writable[0];
      if (!notify) throw new Error('FFF0 服务没有可订阅的通知通道');
      if (!write) throw new Error('FFF0 服务没有可写的指令通道');

      this.notifyChar = notify;
      this.writeChar = write;
      step = `订阅通知 ${notify.uuid.slice(4, 8).toUpperCase()}`;
      notify.addEventListener('characteristicvaluechanged', this.boundNotify);
      await notify.startNotifications();

      const writeId = write.uuid.slice(4, 8).toUpperCase();
      step = `同步风扇状态（写入 ${writeId}）`;
      await this.syncState();
      step = `校时（写入 ${writeId}）`;
      await this.sendCommand(makeTimeCommand());
      if (!this.device?.gatt?.connected) throw new Error('蓝牙连接已断开');
      return device.name || 'SmartFan';
    } catch (error) {
      this.clearConnection();
      if (device.gatt?.connected) device.gatt.disconnect();
      const detail = error instanceof Error ? error.message : String(error);
      throw new Error(`${step}失败：${detail}`, { cause: error });
    }
  }

  async disconnect(): Promise<void> {
    const dev = this.device;
    if (this.notifyChar) {
      try {
        await this.notifyChar.stopNotifications();
      } catch {
        // ignore if already disconnected
      }
    }
    this.clearConnection();
    if (dev?.gatt?.connected) {
      dev.gatt.disconnect();
    }
  }

  sendCommand(payload: Record<string, unknown>): Promise<void> {
    const line = `${JSON.stringify(payload)}\n`;
    const chunks = chunkUtf8Bytes(line, 20);
    const ch = this.writeChar;
    const task = async () => {
      for (const chunk of chunks) {
        if (!ch || ch !== this.writeChar || !this.device?.gatt?.connected) {
          throw new Error('蓝牙连接已断开');
        }
        const copy = new Uint8Array(chunk);
        // Start waiting immediately before writing the terminating newline.
        if (payload.cmd === 'time' && typeof payload.seq === 'number' && chunk === chunks[chunks.length - 1]) {
          this.watchClockSync(payload.seq);
        }
        if (ch.properties.writeWithoutResponse) {
          await ch.writeValueWithoutResponse(copy);
        } else {
          await ch.writeValueWithResponse(copy);
        }
        if (chunks.length > 1) {
          await delay(12);
        }
      }
    };
    this.writeQueue = this.writeQueue.then(task, task);
    return this.writeQueue;
  }
}

/**
 * Web Bluetooth Transparent UART Client (Waveshare RP2040-BLE 0xFFF0)
 * - Slices outbound UTF-8 JSON + "\n" into <=20-byte chunks for min-MTU compatibility
 * - Reassembles inbound Notify chunks into JSON lines while filtering WS-B01 AT replies
 */

export const BLE_SERVICE_FFF0 = 0xfff0;
export const BLE_CHAR_NOTIFY_UUID = '0000fff1-0000-1000-8000-00805f9b34fb';
export const BLE_CHAR_WRITE_UUID = '0000fff2-0000-1000-8000-00805f9b34fb';

const AT_PREFIXES = ['OK', 'ER+', 'TM+', 'TD+', 'TB+', 'TN+', 'T4+', 'TS+'];

const encoder = new TextEncoder();
const decoder = new TextDecoder('utf-8');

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

  push(chunk: Uint8Array): string[] {
    this.buffer += decoder.decode(chunk, { stream: true });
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
  }
}

export interface BleFanCallbacks {
  onFrame: (rawJsonLine: string) => void;
  onDisconnect: () => void;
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
    if (!ch.value) return;
    const view = new Uint8Array(ch.value.buffer, ch.value.byteOffset, ch.value.byteLength);
    for (const line of this.assembler.push(view)) {
      this.callbacks.onFrame(line);
    }
  }

  private handleDisconnect(): void {
    this.cleanupListeners();
    this.device = null;
    this.notifyChar = null;
    this.writeChar = null;
    this.assembler.reset();
    this.callbacks.onDisconnect();
  }

  private cleanupListeners(): void {
    if (this.notifyChar) {
      this.notifyChar.removeEventListener('characteristicvaluechanged', this.boundNotify);
    }
    if (this.device) {
      this.device.removeEventListener('gattserverdisconnected', this.boundDisconnect);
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

    const server = await device.gatt?.connect();
    if (!server) {
      throw new Error('无法连接到设备 GATT 服务');
    }
    const service = await server.getPrimaryService(BLE_SERVICE_FFF0);
    const chars = await service.getCharacteristics();

    this.notifyChar =
      chars.find((c) => c.uuid.toLowerCase() === BLE_CHAR_NOTIFY_UUID) ??
      chars.find((c) => c.properties.notify || c.properties.indicate) ??
      null;
    this.writeChar =
      chars.find((c) => c.uuid.toLowerCase() === BLE_CHAR_WRITE_UUID) ??
      chars.find((c) => c.properties.writeWithoutResponse || c.properties.write) ??
      null;

    if (!this.notifyChar || !this.writeChar) {
      throw new Error('未找到透传串口特征值 (0xFFF1 / 0xFFF2)');
    }

    this.assembler.reset();
    this.notifyChar.addEventListener('characteristicvaluechanged', this.boundNotify);
    await this.notifyChar.startNotifications();

    // Auto sync state & silently push local phone time to DS323x / internal RTC
    await this.sendCommand({ cmd: 'sync' });
    const now = new Date();
    const wday0Mon = (now.getDay() + 6) % 7;
    await this.sendCommand({
      cmd: 'time',
      dt: [
        now.getFullYear(),
        now.getMonth() + 1,
        now.getDate(),
        wday0Mon,
        now.getHours(),
        now.getMinutes(),
        now.getSeconds(),
      ],
    });

    return device.name || 'SmartFan';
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
    this.cleanupListeners();
    if (dev?.gatt?.connected) {
      dev.gatt.disconnect();
    }
    this.device = null;
    this.notifyChar = null;
    this.writeChar = null;
    this.assembler.reset();
  }

  sendCommand(payload: Record<string, unknown>): Promise<void> {
    const line = `${JSON.stringify(payload)}\n`;
    const chunks = chunkUtf8Bytes(line, 20);
    const task = async () => {
      const ch = this.writeChar;
      if (!ch || !this.device?.gatt?.connected) return;
      for (const chunk of chunks) {
        if (!this.device?.gatt?.connected) return;
        const copy = new Uint8Array(chunk);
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

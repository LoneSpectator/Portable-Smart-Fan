/**
 * Web Bluetooth Transparent UART Client Skeleton (Waveshare RP2040-BLE 0xFFF0)
 */

export const BLE_SERVICE_FFF0 = 0xfff0;

export interface BleFanCallbacks {
  onFrame: (rawJsonLine: string) => void;
  onDisconnect: () => void;
}

export class BleFanClient {
  private device: BluetoothDevice | null = null;
  private callbacks: BleFanCallbacks;

  constructor(callbacks: BleFanCallbacks) {
    this.callbacks = callbacks;
  }

  static isSupported(): boolean {
    return typeof navigator !== 'undefined' && Boolean(navigator.bluetooth);
  }

  async connect(): Promise<string> {
    // TODO: Request BLE device (0xFFF0), bind notify/write chars, startNotifications, send sync.
    void this.callbacks;
    throw new Error('BLE client not implemented yet');
  }

  async disconnect(): Promise<void> {
    // TODO: Stop notifications and disconnect GATT server.
    if (this.device?.gatt?.connected) {
      this.device.gatt.disconnect();
    }
    this.device = null;
  }

  async sendCommand(payload: Record<string, unknown>): Promise<void> {
    // TODO: Serialize JSON + "\n", split into <=20-byte chunks, enqueue single-flight BLE writes.
    void payload;
  }
}

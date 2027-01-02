import { annotateSampleGaps, parseSampleBatch } from './sample_stream.js';

const BLE_SERVICE_UUID = '6e400001-b5a3-f393-e0a9-e50e24dcca9e';
const BLE_RX_UUID = '6e400002-b5a3-f393-e0a9-e50e24dcca9e';
const BLE_TX_UUID = '6e400003-b5a3-f393-e0a9-e50e24dcca9e';
const BLE_SAMPLE_UUID = '6e400004-b5a3-f393-e0a9-e50e24dcca9e';
const BLE_DEVICE_NAME = 'INA226-SCPI';
const BLE_CHUNK_SIZE = 20;
const BLE_RESPONSE_TIMEOUT_MS = 1500;

export class BLEClient {
  constructor(onStatus, onConnectionChange, onConnectionState, onSampleHandler) {
    this._onStatus = onStatus;
    this._onConnectionChange = onConnectionChange;
    this._onConnectionState = onConnectionState;
    this._device = null;
    this._rx = null;
    this._tx = null;
    this._sample = null;
    this._sampleHandler = onSampleHandler ?? (() => {});
    this._lastSampleSequence = null;
    this._queue = Promise.resolve();
    this.connected = false;
    this._handleSampleNotification = event => this._onSampleNotification(event);
  }

  setSampleHandler(handler) {
    this._sampleHandler = handler;
  }

  async connect() {
    const buttons = document.querySelectorAll('.connect-button');
    let device = null;
    let handleDisconnect = null;
    let stage = 'checking Web Bluetooth support';
    buttons.forEach(button => { button.disabled = true; });
    this._onConnectionState?.('connecting');
    try {
      if (!navigator.bluetooth) {
        throw new Error('Web Bluetooth is unavailable. Use a supported browser on HTTPS or localhost.');
      }

      this._onStatus('Select INA226-SCPI...');
      stage = 'opening the device picker';
      device = await navigator.bluetooth.requestDevice({
        filters: [{ name: BLE_DEVICE_NAME }],
        optionalServices: [BLE_SERVICE_UUID]
      });
      handleDisconnect = () => {
        if (this._device !== device) return;
        device.removeEventListener('gattserverdisconnected', handleDisconnect);
        this.connected = false;
        this._sample?.removeEventListener('characteristicvaluechanged', this._handleSampleNotification);
        this._device = null;
        this._rx = null;
        this._tx = null;
        this._sample = null;
        this._lastSampleSequence = null;
        this._onConnectionChange(false);
        this._onConnectionState?.('disconnected');
        this._onStatus('Disconnected');
      };
      device.addEventListener('gattserverdisconnected', handleDisconnect);

      stage = 'connecting to the device';
      let server = await device.gatt.connect();
      stage = 'discovering the UART service';
      let service;
      try {
        service = await server.getPrimaryService(BLE_SERVICE_UUID);
      } catch (error) {
        if (device.gatt.connected) throw error;
        stage = 'reconnecting after the GATT server disconnected';
        server = await device.gatt.connect();
        stage = 'rediscovering the UART service';
        service = await server.getPrimaryService(BLE_SERVICE_UUID);
      }
      stage = 'finding the UART RX characteristic';
      this._rx = await service.getCharacteristic(BLE_RX_UUID);
      stage = 'finding the UART TX characteristic';
      this._tx = await service.getCharacteristic(BLE_TX_UUID);
      stage = 'finding the sample stream characteristic';
      this._sample = await service.getCharacteristic(BLE_SAMPLE_UUID);
      stage = 'subscribing to sample notifications';
      this._sample.addEventListener('characteristicvaluechanged', this._handleSampleNotification);
      await this._sample.startNotifications();
      if (!device.gatt.connected) throw new Error('GATT server disconnected during setup');
      this._lastSampleSequence = null;
      this._device = device;
      this.connected = true;
      this._onConnectionChange(true);
      this._onConnectionState?.('connected');
      this._onStatus('BLE Connected', true);
    } catch (error) {
      this.connected = false;
      this._device = null;
      this._rx = null;
      this._tx = null;
      this._sample?.removeEventListener('characteristicvaluechanged', this._handleSampleNotification);
      this._sample = null;
      this._lastSampleSequence = null;
      if (device && handleDisconnect) {
        device.removeEventListener('gattserverdisconnected', handleDisconnect);
      }
      if (device?.gatt?.connected) device.gatt.disconnect();
      this._onConnectionState?.('disconnected');
      this._onStatus(`Connect failed while ${stage}: ${error.message}`);
    } finally {
      buttons.forEach(button => { button.disabled = false; });
    }
  }

  async startSampleStream() {
    if (!this.connected || !this._sample) throw new Error('BLE sample stream is unavailable');
    this._lastSampleSequence = null;
    await this.query('STREAM:START');
  }

  async stopSampleStream() {
    if (!this.connected) return;
    try {
      await this.query('STREAM:STOP');
    } finally {
      this._lastSampleSequence = null;
    }
  }

  _onSampleNotification(event) {
    let batch;
    try {
      batch = parseSampleBatch(event.target.value);
    } catch (error) {
      this._onStatus(error.message);
      return;
    }
    const gapInfo = annotateSampleGaps(
      batch.samples,
      this._lastSampleSequence,
      batch.overflow
    );
    this._lastSampleSequence = gapInfo.lastSequence;
    this._sampleHandler(gapInfo.samples, gapInfo);
  }

  async query(command) {
    const run = async () => {
      if (!this.connected || !this._device?.gatt?.connected || !this._rx || !this._tx) {
        throw new Error('BLE is not connected');
      }

      const previous = await this._tx.readValue();
      const previousSequence = previous.byteLength ? previous.getUint8(0) : 0;
      const bytes = new TextEncoder().encode(command + '\n');
      for (let offset = 0; offset < bytes.length; offset += BLE_CHUNK_SIZE) {
        const chunk = bytes.slice(offset, offset + BLE_CHUNK_SIZE);
        if (this._rx.writeValueWithoutResponse) {
          await this._rx.writeValueWithoutResponse(chunk);
        } else {
          await this._rx.writeValue(chunk);
        }
      }

      const deadline = Date.now() + BLE_RESPONSE_TIMEOUT_MS;
      let result = null;
      while (Date.now() < deadline) {
        const value = await this._tx.readValue();
        if (value.byteLength && value.getUint8(0) !== previousSequence) {
          const payload = new Uint8Array(value.buffer, value.byteOffset + 1, value.byteLength - 1);
          result = new TextDecoder().decode(payload).trim();
          break;
        }
        await new Promise(resolve => setTimeout(resolve, 10));
      }

      if (result === null) throw new Error('Timed out waiting for a BLE response');
      if (result.startsWith('ERR:')) throw new Error(result);
      return result;
    };

    const queued = this._queue.then(run, run);
    this._queue = queued.catch(() => {});
    return queued;
  }
}

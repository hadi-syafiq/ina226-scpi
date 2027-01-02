import assert from 'node:assert/strict';
import test from 'node:test';
import { BLEClient } from '../web/js/ble.js';

class FakeDevice extends EventTarget {
  constructor(service) {
    super();
    this.service = service;
    this.connectCalls = 0;
    this.serviceCalls = 0;
    this.gatt = {
      connected: false,
      connect: async () => {
        this.connectCalls += 1;
        this.gatt.connected = true;
        return {
          getPrimaryService: async () => {
            this.serviceCalls += 1;
            if (this.serviceCalls === 1) {
              this.gatt.connected = false;
              this.dispatchEvent(new Event('gattserverdisconnected'));
              throw new Error('GATT Server is disconnected');
            }
            return this.service;
          }
        };
      },
      disconnect: () => {
        this.gatt.connected = false;
        this.dispatchEvent(new Event('gattserverdisconnected'));
      }
    };
  }
}

test('reconnects once when GATT disconnects during UART service discovery', async () => {
  const characteristic = {
    addEventListener() {},
    removeEventListener() {},
    async startNotifications() {}
  };
  const service = { async getCharacteristic() { return characteristic; } };
  const device = new FakeDevice(service);
  const button = { disabled: false };
  const previousDocument = Object.getOwnPropertyDescriptor(globalThis, 'document');
  const previousNavigator = Object.getOwnPropertyDescriptor(globalThis, 'navigator');
  const connectionChanges = [];
  const connectionStates = [];
  const statuses = [];

  Object.defineProperty(globalThis, 'document', {
    configurable: true,
    value: { querySelectorAll: () => [button] }
  });
  Object.defineProperty(globalThis, 'navigator', {
    configurable: true,
    value: {
      bluetooth: {
        async requestDevice() {
          return device;
        }
      }
    }
  });

  try {
    const client = new BLEClient(
      status => statuses.push(status),
      connected => connectionChanges.push(connected),
      state => connectionStates.push(state)
    );

    await client.connect();

    assert.equal(device.connectCalls, 2);
    assert.equal(device.serviceCalls, 2);
    assert.equal(client.connected, true);
    assert.deepEqual(connectionChanges, [true]);
    assert.deepEqual(connectionStates, ['connecting', 'connected']);
    assert.equal(statuses.at(-1), 'BLE Connected');
    assert.equal(button.disabled, false);

    device.gatt.disconnect();
    assert.equal(client.connected, false);
    assert.deepEqual(connectionChanges, [true, false]);
    assert.deepEqual(connectionStates, ['connecting', 'connected', 'disconnected']);
    assert.equal(statuses.at(-1), 'Disconnected');
  } finally {
    if (previousDocument) Object.defineProperty(globalThis, 'document', previousDocument);
    else delete globalThis.document;
    if (previousNavigator) Object.defineProperty(globalThis, 'navigator', previousNavigator);
    else delete globalThis.navigator;
  }
});

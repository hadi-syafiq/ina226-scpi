import { BLEClient } from './ble.js';
import { setupCalibration } from './calibration.js';
import { setupCurrentSettings } from './current.js';

function setConnectionStatus(message, connected = false) {
  const status = document.getElementById('status');
  status.textContent = message;
  status.className = connected ? 'badge ok' : 'badge err';
}

let refreshCalibration;
let refreshCurrentSettings;

const client = new BLEClient(
  (message, connected = false) => setConnectionStatus(message, connected),
  connected => {
    document.getElementById('btn-connect').textContent = connected ? 'Reconnect' : 'Connect device';
    if (connected) {
      Promise.all([refreshCalibration(), refreshCurrentSettings()])
        .catch(error => setConnectionStatus(error.message));
    }
  }
);

refreshCalibration = setupCalibration(client, setConnectionStatus);
refreshCurrentSettings = setupCurrentSettings(client, setConnectionStatus, () => {});

document.getElementById('btn-connect').addEventListener('click', () => client.connect());

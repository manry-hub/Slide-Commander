const { invoke } = window.__TAURI__.core;
const { listen } = window.__TAURI__.event;

const MODE_HINTS = {
  wifi: 'Connect phone & laptop to the same Wi-Fi, then scan the QR code.',
  hotspot: 'Turn on phone hotspot and connect laptop (works offline without mobile data).',
  usb: 'Enable USB Debugging on Android, plug in USB, and tap Allow on your phone.',
};

const TARGET_LABELS = {
  wifi: 'Network Interface / IP',
  hotspot: 'Hotspot Interface / IP',
  usb: 'Android Device (ADB)',
};

let currentMode = 'wifi';
let isRunning = false;
let isBusy = false;
let lastClientCount = 0;
let activeUrl = '';

const $statusPill = document.getElementById('status-pill');
const $statusText = document.getElementById('status-text');
const $modeHint = document.getElementById('mode-hint');
const $targetLabel = document.getElementById('target-label');
const $targetSelect = document.getElementById('target-select');
const $btnRefresh = document.getElementById('btn-refresh');
const $portInput = document.getElementById('port-input');
const $btnToggle = document.getElementById('btn-toggle');
const $banner = document.getElementById('banner');
const $qrBox = document.getElementById('qr-box');
const $urlText = document.getElementById('url-text');
const $btnCopy = document.getElementById('btn-copy');
const $btnOpen = document.getElementById('btn-open');
const $backendLabel = document.getElementById('backend-label');
const $adbLabel = document.getElementById('adb-label');
const $tabs = Array.from(document.querySelectorAll('.mode-tab'));

function setStatus(text, kind) {
  $statusText.textContent = text;
  $statusPill.className = 'status-pill' + (kind ? ' ' + kind : '');
}

function showBanner(msg, kind = '') {
  if (!msg) {
    $banner.hidden = true;
    $banner.textContent = '';
    $banner.className = 'banner';
    return;
  }
  $banner.hidden = false;
  $banner.textContent = msg;
  $banner.className = 'banner' + (kind ? ' ' + kind : '');
}

function clearQr() {
  activeUrl = '';
  $qrBox.classList.remove('ready');
  $qrBox.innerHTML = '<span class="qr-empty">Start the server to generate<br />a scannable QR code</span>';
  $urlText.textContent = '—';
  $btnCopy.disabled = true;
  $btnOpen.disabled = true;
}

async function renderQr(url) {
  activeUrl = url;
  $urlText.textContent = url;
  $btnCopy.disabled = false;
  $btnOpen.disabled = false;
  try {
    const svg = await invoke('get_qr_svg', { url });
    $qrBox.classList.add('ready');
    $qrBox.innerHTML = svg;
  } catch (err) {
    $qrBox.classList.remove('ready');
    $qrBox.innerHTML = '<span class="qr-empty">QR error</span>';
  }
}

async function refreshTargets() {
  $targetSelect.innerHTML = '';
  if (currentMode === 'usb') {
    try {
      const devices = await invoke('list_adb_devices');
      if (!devices.length) {
        $targetSelect.innerHTML = '<option value="">No Android device detected</option>';
        if (!isRunning) showBanner('Plug in USB and enable USB Debugging on your phone.', '');
        return;
      }
      devices.forEach(d => {
        const opt = document.createElement('option');
        opt.value = d.serial;
        opt.textContent = `${d.serial} (${d.state})`;
        $targetSelect.appendChild(opt);
      });
      const auth = devices.find(d => d.state === 'device');
      if (auth) {
        $targetSelect.value = auth.serial;
        if (!isRunning) showBanner('');
      } else {
        showBanner('Unlock your phone and tap Allow for USB Debugging.', '');
      }
    } catch (err) {
      $targetSelect.innerHTML = '<option value="">ADB unavailable</option>';
      showBanner(String(err), 'error');
    }
    return;
  }

  try {
    const ifaces = await invoke('list_interfaces', { mode: currentMode });
    if (!ifaces.length) {
      $targetSelect.innerHTML = '<option value="127.0.0.1">127.0.0.1 (no LAN/Hotspot)</option>';
      showBanner('No active Wi-Fi or Hotspot IPv4 detected yet. Connect and click Refresh.', '');
      return;
    }
    ifaces.forEach(i => {
      const opt = document.createElement('option');
      opt.value = i.ip;
      const tag = currentMode === 'hotspot' && i.is_hotspot ? ' [Hotspot]' : '';
      opt.textContent = `${i.ip} (${i.iface})${tag}`;
      $targetSelect.appendChild(opt);
    });
    if (!isRunning) showBanner('');
  } catch (err) {
    showBanner(String(err), 'error');
  }
}

async function selectMode(mode) {
  if (mode === currentMode || isBusy) return;
  currentMode = mode;
  $tabs.forEach(t => {
    const active = t.dataset.mode === mode;
    t.classList.toggle('active', active);
    t.setAttribute('aria-selected', String(active));
  });
  $modeHint.textContent = MODE_HINTS[mode];
  $targetLabel.textContent = TARGET_LABELS[mode];
  await refreshTargets();
  if (isRunning) {
    showBanner(`Switching to ${mode.toUpperCase()}…`, '');
    await startServer();
  }
}

async function startServer() {
  if (isBusy) return;
  const port = parseInt($portInput.value, 10);
  if (!Number.isInteger(port) || port < 1024 || port > 65535) {
    showBanner('Port must be between 1024 and 65535.', 'error');
    return;
  }
  isBusy = true;
  lastClientCount = 0;
  setStatus('STARTING', 'busy');
  $btnToggle.disabled = true;

  const selected = $targetSelect.value || null;
  const payload = {
    mode: currentMode,
    port,
    hostIp: currentMode === 'usb' ? null : selected,
    serial: currentMode === 'usb' ? selected : null,
  };

  try {
    const info = await invoke('start_server', payload);
    isRunning = true;
    $portInput.disabled = true;
    $btnToggle.textContent = 'Stop Server';
    $btnToggle.classList.add('stop');
    const count = Math.max(lastClientCount, Number(info.clients || 0));
    if (count > 0) {
      setStatus(count > 1 ? `CONNECTED (${count})` : 'CONNECTED', 'online');
    } else {
      setStatus('WAITING FOR PHONE', 'waiting');
    }
    showBanner('');
    await renderQr(info.url);
  } catch (err) {
    isRunning = false;
    lastClientCount = 0;
    $portInput.disabled = false;
    $btnToggle.textContent = 'Start Server';
    $btnToggle.classList.remove('stop');
    setStatus('STOPPED', '');
    clearQr();
    showBanner(String(err), 'error');
  } finally {
    isBusy = false;
    $btnToggle.disabled = false;
  }
}

async function stopServer() {
  if (isBusy) return;
  isBusy = true;
  $btnToggle.disabled = true;
  try {
    await invoke('stop_server');
  } finally {
    isRunning = false;
    isBusy = false;
    lastClientCount = 0;
    $portInput.disabled = false;
    $btnToggle.textContent = 'Start Server';
    $btnToggle.classList.remove('stop');
    $btnToggle.disabled = false;
    setStatus('STOPPED', '');
    clearQr();
  }
}

$tabs.forEach(tab => tab.addEventListener('click', () => selectMode(tab.dataset.mode)));
$btnRefresh.addEventListener('click', refreshTargets);
$btnToggle.addEventListener('click', () => (isRunning ? stopServer() : startServer()));
$targetSelect.addEventListener('change', async () => {
  if (isRunning && currentMode !== 'usb' && $targetSelect.value) {
    const port = parseInt($portInput.value, 10) || 5000;
    try {
      await invoke('set_display_ip', { ip: $targetSelect.value });
    } catch (_) {}
    await renderQr(`http://${$targetSelect.value}:${port}`);
  }
});
$btnCopy.addEventListener('click', async () => {
  if (!activeUrl) return;
  try {
    await navigator.clipboard.writeText(activeUrl);
    showBanner(`Copied: ${activeUrl}`, 'ok');
  } catch (_) {
    showBanner('Copy failed — select the URL manually.', 'error');
  }
});
$btnOpen.addEventListener('click', () => {
  if (activeUrl) invoke('open_url', { url: activeUrl });
});

listen('sc-clients', e => {
  const count = Number(e.payload || 0);
  lastClientCount = count;
  if (!isRunning) return;
  if (count > 0) {
    setStatus(count > 1 ? `CONNECTED (${count})` : 'CONNECTED', 'online');
  } else {
    setStatus('WAITING FOR PHONE', 'waiting');
  }
});

listen('sc-server-error', e => {
  showBanner(String(e.payload), 'error');
});

async function init() {
  try {
    const state = await invoke('get_initial_state');
    $backendLabel.textContent = `Input: ${state.backend}`;
    $adbLabel.textContent = state.adb_available ? 'ADB: ready' : 'ADB: missing';
  } catch (err) {
    $backendLabel.textContent = 'Input: unknown';
  }
  await refreshTargets();
}

init();

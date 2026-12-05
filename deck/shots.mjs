// Fresh 1600×900 screenshots of our own dashboard for the deck (headless Edge/Chrome over CDP).
//   node deck/shots.mjs [baseUrl]      default http://127.0.0.1:8090  → deck/assets/{game,tree}.png
// Reads the running dashboard only (team/dashboard.py); never stops it.
import { spawn } from 'node:child_process';
import { mkdirSync, writeFileSync, existsSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { tmpdir } from 'node:os';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const BASE = (process.argv[2] ?? 'http://127.0.0.1:8090').replace(/\/$/, '');
const OUT = join(HERE, 'assets');
const W = 1600, H = 900, PORT = 9352;
const BROWSER = ['C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe', 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  '/usr/bin/google-chrome', '/usr/bin/chromium'].find(existsSync);
if (!BROWSER) throw new Error('no Chrome/Edge found');
mkdirSync(OUT, { recursive: true });
const sleep = ms => new Promise(r => setTimeout(r, ms));
const br = spawn(BROWSER, ['--headless=new', `--remote-debugging-port=${PORT}`, `--user-data-dir=${join(tmpdir(), 'spicerush-shots-' + Date.now())}`,
  '--no-first-run', '--hide-scrollbars', `--window-size=${W},${H}`, 'about:blank'], { stdio: 'ignore' });

async function target() {
  for (let i = 0; i < 50; i++) { try { const r = await fetch(`http://127.0.0.1:${PORT}/json/new?about:blank`, { method: 'PUT' }); if (r.ok) return r.json(); } catch { /* not up */ } await sleep(200); }
  throw new Error('browser did not start');
}
function cdp(url) {
  const ws = new WebSocket(url); let id = 0; const pending = new Map();
  ws.onmessage = e => { const m = JSON.parse(e.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); } };
  const ready = new Promise(r => (ws.onopen = r));
  return { ready, send: (method, params = {}) => new Promise(r => { const k = ++id; pending.set(k, r); ws.send(JSON.stringify({ id: k, method, params })); }) };
}

try {
  const c = cdp((await target()).webSocketDebuggerUrl); await c.ready;
  await c.send('Page.enable'); await c.send('Runtime.enable');
  await c.send('Emulation.setDeviceMetricsOverride', { width: W, height: H, deviceScaleFactor: 1, mobile: false });
  const js = async e => (await c.send('Runtime.evaluate', { expression: e, awaitPromise: true, returnByValue: true })).result?.result?.value;
  const go = async (p, ms = 4000) => { await c.send('Page.navigate', { url: BASE + p }); await sleep(ms); };
  const waitFor = async (e, ms = 120000) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { if (await js(e)) return true; await sleep(500); } return false; };
  const shot = async name => { const s = await c.send('Page.captureScreenshot', { format: 'png' }); writeFileSync(join(OUT, name + '.png'), Buffer.from(s.result.data, 'base64')); console.log('shot', name); };

  await go('/'); await shot('tree');
  await go('/map');
  // "Watch a game": third tab, run one game, park the slider late in the game
  await js(`document.querySelectorAll('nav button')[2]?.click()`); await sleep(800);
  await js(`document.getElementById('run')?.click()`);
  if (!(await waitFor(`!!document.querySelector('#storetab table')`))) throw new Error('game replay did not render (is spicesim.dll built / SPICESIM_LIB set?)');
  await js(`(() => { const s = document.getElementById('slider'); s.value = String(Math.round(+s.max * 0.8)); s.dispatchEvent(new Event('input', { bubbles: true })); })()`);
  await sleep(1500); await shot('game');
} finally { br.kill(); }

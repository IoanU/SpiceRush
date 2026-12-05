// Entry point: admin login (secret kept in memory only), then one screen.
import { setAdminSecret, admin } from './api.mjs';
import { attach, importGame } from './controller.mjs';
import { toast } from './dom.mjs';
import { openSetup } from './setup.mjs';
import { mountMap } from './map.mjs';
import { mountBoard } from './board.mjs';
import { mountCharts, draw as drawChart } from './charts.mjs';
import { mountLog } from './log.mjs';
import { mountTimeline } from './timeline.mjs';
import { notify, state } from './state.mjs';

const $ = id => document.getElementById(id);

function mountTabs() {
  const tabs = $('bottom-tabs');
  tabs.addEventListener('click', e => {
    const tab = e.target.dataset.tab; if (!tab) return;
    tabs.querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.tab === tab));
    $('standings').hidden = tab !== 'standings';
    $('chart-box').hidden = tab !== 'chart';
    $('chart-metrics').hidden = tab !== 'chart';
    if (tab === 'chart') drawChart();
  });
}

async function start() {
  $('login').hidden = true; $('app').hidden = false;
  mountMap(); mountBoard(); mountCharts(); mountLog(); mountTimeline(); mountTabs();
  $('btn-new').addEventListener('click', () => openSetup());
  $('btn-import').addEventListener('click', () => $('import-file').click());
  $('import-file').addEventListener('change', async e => {
    const file = e.target.files?.[0];
    e.target.value = '';   // the same file can be picked again
    if (!file) return;
    try { importGame(JSON.parse(await file.text())); }
    catch (error) { toast(`Cannot import ${file.name}: ${error.message}`); }
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && (state.selection.team || state.selection.store)) { state.selection = {}; notify('select'); }
  });
  await attach();
  notify('match', 'standings', 'map', 'charts', 'auction', 'log', 'select', 'view');
}

$('login').hidden = false;
$('login-form').addEventListener('submit', async e => {
  e.preventDefault();
  setAdminSecret($('login-secret').value);
  try { await admin.verify(); $('login-secret').value = ''; await start(); }
  catch (error) { setAdminSecret(''); $('login-error').textContent = error.status === 401 || error.status === 403 ? 'Wrong admin secret' : error.message; }
});

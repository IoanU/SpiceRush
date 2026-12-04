// Entry point: admin login (secret kept in memory only), then one screen.
import { setAdminSecret, admin } from './api.mjs';
import { attach } from './controller.mjs';
import { openSetup } from './setup.mjs';
import { mountMap } from './map.mjs';
import { mountBoard } from './board.mjs';
import { mountCharts } from './charts.mjs';
import { notify, state } from './state.mjs';

const $ = id => document.getElementById(id);

async function start() {
  $('login').hidden = true; $('app').hidden = false;
  mountMap(); mountBoard(); mountCharts();
  $('btn-new').addEventListener('click', () => openSetup());
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && (state.selection.team || state.selection.store)) { state.selection = {}; notify('select'); } });
  await attach();
  notify('match', 'roster', 'leaderboard', 'map', 'charts', 'auction', 'results', 'select');
}

$('login').hidden = false;
$('login-form').addEventListener('submit', async e => {
  e.preventDefault();
  setAdminSecret($('login-secret').value);
  try { await admin.verify(); $('login-secret').value = ''; await start(); }
  catch (error) { setAdminSecret(''); $('login-error').textContent = error.status === 401 || error.status === 403 ? 'Wrong admin secret' : error.message; }
});

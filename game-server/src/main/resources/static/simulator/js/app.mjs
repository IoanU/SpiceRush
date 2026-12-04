// Entry point: admin login (memory only), tabs, collapsible panels, wiring.
import { setAdminSecret, admin } from './api.mjs';
import { attach, startAuction, cancelGame, prepareNew } from './controller.mjs';
import { mountSetup } from './setup.mjs';
import { mountMap } from './mapPanel.mjs';
import { mountPanels } from './panels.mjs';
import { mountCharts } from './charts.mjs';
import { mountAuction } from './auction.mjs';
import { mountMarket } from './market.mjs';
import { mountEvents } from './events.mjs';
import { mountRoster } from './roster.mjs';
import { mountPlayer } from './player.mjs';
import { mountResults } from './results.mjs';
import { notify } from './state.mjs';
import { toast } from './dom.mjs';

const $ = id => document.getElementById(id);

async function start() {
  $('login').hidden = true; $('app').hidden = false;
  mountPanels(); mountMap(); mountCharts(); mountEvents();
  mountAuction($('panel-auction')); mountMarket($('panel-market')); mountRoster($('panel-roster'));
  mountPlayer($('panel-player')); mountResults($('panel-results'));
  await mountSetup($('panel-setup'));
  document.querySelectorAll('.tabs button').forEach(b => b.addEventListener('click', () => {
    document.querySelectorAll('.tabs button').forEach(x => x.classList.toggle('active', x === b));
    document.querySelectorAll('.panel').forEach(p => p.classList.toggle('active', p.dataset.panel === b.dataset.tab));
  }));
  document.querySelectorAll('[data-collapse]').forEach(b => b.addEventListener('click', () => {
    const side = $(b.dataset.collapse), layout = document.querySelector('.layout');
    side.classList.toggle('collapsed');
    layout.classList.toggle(b.dataset.collapse === 'side-left' ? 'left-collapsed' : 'right-collapsed', side.classList.contains('collapsed'));
    b.textContent = side.classList.contains('collapsed') === (b.dataset.collapse === 'side-left') ? '⟩' : '⟨';
  }));
  const guard = fn => async () => { try { await fn(); } catch (error) { toast(error.message); } };
  $('btn-start-auction').addEventListener('click', guard(startAuction));
  $('btn-cancel').addEventListener('click', guard(async () => { if (confirm('Cancel the running game?')) await cancelGame(); }));
  $('btn-new').addEventListener('click', () => { prepareNew(); document.querySelector('[data-tab="setup"]').click(); });
  await attach();
  notify('match', 'roster', 'leaderboard', 'map', 'charts', 'auction', 'market', 'results');
}

$('login').hidden = false;
$('login-form').addEventListener('submit', async e => {
  e.preventDefault();
  setAdminSecret($('login-secret').value);
  try { await admin.verify(); $('login-secret').value = ''; await start(); }
  catch (error) { setAdminSecret(''); $('login-error').textContent = error.status === 401 || error.status === 403 ? 'Wrong admin secret' : error.message; }
});

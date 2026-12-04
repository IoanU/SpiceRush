// Top bar, KPI strip, live leaderboard and the inspection panel (team / store / zone).
import { state, subscribe, notify, displayName } from './state.mjs';
import { colorOf, symbolOf } from './colors.mjs';
import { el, fmt } from './dom.mjs';
import { admin } from './api.mjs';

export function mountPanels() {
  subscribe('match', topbar); subscribe('match', kpis); subscribe('leaderboard', kpis);
  subscribe('leaderboard', leaderboard); subscribe('roster', leaderboard);
  subscribe('inspector', inspector); subscribe('market', inspector);
}

function topbar() {
  const m = state.match, g = m.game;
  const phase = document.getElementById('phase');
  phase.textContent = m.phase ?? (g ? g.status : 'no game'); phase.dataset.phase = m.phase ?? '';
  const total = g?.playingTicks;
  document.getElementById('tick').textContent = `Tick ${m.phase === 'PLAYING' || m.phase === 'FINISHED' ? m.tick : '—'} / ${total ?? '—'}`;
  document.getElementById('progress-bar').style.width = total ? `${Math.min(100, 100 * m.tick / total)}%` : '0';
  const conn = document.getElementById('conn'); conn.textContent = `stream: ${m.connection}`; conn.dataset.state = m.connection;
  document.getElementById('game-name').textContent = g ? `#${g.gameId} ${g.gameName} · ${g.status}` : '';
  document.getElementById('btn-start-auction').disabled = !(g && g.status === 'CREATED' && (m.phase ?? 'LOBBY') === 'LOBBY');
  document.getElementById('btn-cancel').disabled = !(g && ['CREATED', 'AUCTION', 'PLAYING'].includes(g.status));
}

function kpis() {
  const m = state.match, lb = m.leaderboard, owned = [...m.stores.values()].filter(s => s.owner).length;
  const best = [...lb].sort((a, b) => b.score - a.score)[0];
  const open = [...m.auctions.values()].filter(r => r.status === 'OPEN').length;
  const cells = [['Leader', best ? `${symbolOf(best.teamName)} ${displayName(best.teamName)}` : '—'],
    ['Top net worth', fmt.n(best?.score)], ['Teams', m.roster.length || lb.length || '—'],
    ['Stores owned', `${owned} / ${m.stores.size || '—'}`], ['Open auction rounds', open],
    ['Active contracts', m.snapshotAvailable === false ? fmt.na : m.contracts.filter(c => c.status === 'ACTIVE').length]];
  document.getElementById('kpis').replaceChildren(...cells.map(([l, v]) =>
    el('div', { class: 'kpi' }, [el('div', { class: 'label' }, l), el('div', { class: 'value' }, v)])));
}

function leaderboard() {
  const m = state.match, rows = [...m.leaderboard].sort((a, b) => b.score - a.score);
  const prev = m.history.length > 1 ? m.history[m.history.length - 2].teams : {};
  const max = Math.max(1, ...rows.map(r => r.score));
  const lobby = new Map(m.roster.map(t => [t.name, t]));
  const list = rows.length ? rows : m.roster.map(t => ({ teamName: t.name, score: null }));
  document.getElementById('leaderboard').replaceChildren(...list.map((r, i) => {
    const t = lobby.get(r.teamName), was = prev[r.teamName]?.rank, delta = was ? was - (i + 1) : 0;
    const status = r.classificationStatus ?? t?.classificationStatus;
    return el('div', { class: 'lb-row', onclick: () => { state.selection = { team: r.teamName }; notify('inspector'); } }, [
      el('span', { class: 'muted' }, rows.length ? i + 1 : '·'),
      el('span', {}, [el('span', { style: { color: colorOf(r.teamName) } }, symbolOf(r.teamName) + ' '), displayName(r.teamName), ' ',
        t && !t.connected && m.phase !== 'FINISHED' ? el('span', { class: 'badge bad' }, 'offline') : null,
        status && status !== 'OK' && status !== 'QUALIFIED' ? el('span', { class: 'badge bad' }, status) : null,
        delta ? el('span', { class: 'delta ' + (delta > 0 ? 'ok' : 'error') }, delta > 0 ? ` ▲${delta}` : ` ▼${-delta}`) : null]),
      el('span', { class: 'num' }, fmt.n(r.score)),
      el('div', { class: 'bar' }, el('i', { style: { width: `${100 * (r.score ?? 0) / max}%`, background: colorOf(r.teamName) } })),
    ]);
  }));
}

async function inspector() {
  const node = document.getElementById('inspector'), sel = state.selection, m = state.match;
  if (sel.store) {
    const s = m.stores.get(sel.store) ?? {}, zones = m.zones.filter(z => z.stores.includes(sel.store)).map(z => z.name);
    const contracts = m.contracts.filter(c => c.storeName === sel.store && ['ACTIVE', 'QUEUED'].includes(c.status));
    let detail = null;
    if (s.id) detail = await admin.store(s.id).catch(() => null);   // official per-store view (admin sees inventory)
    node.replaceChildren(el('h3', {}, `Store · ${sel.store}`), el('dl', { class: 'kv' }, kv([
      ['Owner', s.owner ? `${symbolOf(s.owner)} ${displayName(s.owner)}` : 'unowned'], ['Rating', fmt.d(s.rating)],
      ['Shelf capacity', fmt.n(s.shelfCapacity ?? detail?.shelfCapacity)],
      ['Inventory', s.inventory ?? (detail?.inventory ? detail.inventory.reduce((a, i) => a + i.quantity, 0) : fmt.na)],
      ['Shelf utilization', s.inventory != null && s.shelfCapacity ? fmt.pct(s.inventory / s.shelfCapacity) : fmt.na],
      ['Price', detail?.pricing?.map(p => p.price).join(', ') || s.prices?.join(', ') || fmt.na],
      ['Zones', zones.join(', ') || '—'], ['Active/queued contracts', contracts.length],
      ['Revenue (server)', s.financials?.revenue != null ? fmt.n(s.financials.revenue) : fmt.na]])));
  } else if (sel.zone) {
    const z = m.zones.find(z => z.name === sel.zone);
    const stores = (z?.stores ?? []).map(n => m.stores.get(n) ?? { name: n });
    node.replaceChildren(el('h3', {}, `Zone · ${sel.zone}`), el('dl', { class: 'kv' }, kv([
      ['Population', fmt.n(z?.population)], ['Stores', stores.length],
      ['Owned', stores.filter(s => s.owner).length], ['Avg rating', fmt.d(avg(stores.map(s => s.rating)))]])),
      el('ul', {}, stores.map(s => el('li', {}, `${s.name} — ${s.owner ? displayName(s.owner) : 'unowned'} (${fmt.d(s.rating)})`))));
  } else if (sel.team) {
    const row = m.leaderboard.find(r => r.teamName === sel.team), own = [...m.stores.values()].filter(s => s.owner === sel.team);
    const contracts = m.contracts.filter(c => c.team === sel.team);
    node.replaceChildren(el('h3', { style: { color: colorOf(sel.team) } }, `${symbolOf(sel.team)} ${displayName(sel.team)}`),
      el('dl', { class: 'kv' }, kv([['Net worth (score)', fmt.n(row?.score)], ['Cash balance', fmt.n(row?.balance)],
        ['Total revenue', fmt.n(row?.totalRevenue)], ['Stores', own.length], ['Avg rating', fmt.d(avg(own.map(s => s.rating)))],
        ['Inventory', m.snapshotAvailable ? fmt.n(own.reduce((a, s) => a + (s.inventory ?? 0), 0)) : fmt.na],
        ['Active contracts', contracts.filter(c => c.status === 'ACTIVE').length],
        ['Queued contracts', contracts.filter(c => c.status === 'QUEUED').length],
        ['Classification', row?.classificationStatus ?? '—']])),
      el('ul', {}, own.map(s => el('li', {}, `${s.name}: rating ${fmt.d(s.rating)}, stock ${s.inventory ?? '—'}/${s.shelfCapacity ?? '—'}, price ${s.prices?.join(', ') || '—'}`))));
  } else node.replaceChildren();
}
const kv = pairs => pairs.flatMap(([k, v]) => [el('dt', {}, k), el('dd', {}, String(v))]);
const avg = xs => { const v = xs.filter(Number.isFinite); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null; };

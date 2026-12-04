// Market inspection: stores, suppliers and contracts with filters and sorting.
import { state, subscribe, notify, displayName } from './state.mjs';
import { symbolOf } from './colors.mjs';
import { el, fmt, table } from './dom.mjs';

let root, view = 'stores', teamFilter = '', statusFilter = '', search = '';
const sorts = { stores: { key: 'rating', dir: 'desc' }, suppliers: { key: 'pricePerUnit', dir: 'asc' }, contracts: { key: 'id', dir: 'desc' } };

export function mountMarket(container) { root = container; subscribe('market', render); subscribe('roster', render); render(); }

function sortBy(key) { const s = sorts[view]; sorts[view] = { key, dir: s.key === key && s.dir === 'desc' ? 'asc' : 'desc' }; render(); }
const who = t => t ? `${symbolOf(t)} ${displayName(t)}` : 'unowned';

function render() {
  const m = state.match, teams = [...new Set([...m.stores.values()].map(s => s.owner).filter(Boolean))].sort();
  const head = el('div', { class: 'row' }, [
    ...['stores', 'suppliers', 'contracts'].map(v => el('button', { class: v === view ? 'primary' : '', onclick: () => { view = v; render(); } }, v)),
    el('select', { onchange: e => { teamFilter = e.target.value; render(); } }, [el('option', { value: '' }, 'all teams'),
      ...teams.map(t => el('option', { value: t, selected: t === teamFilter }, displayName(t)))]),
    view === 'contracts' ? el('select', { onchange: e => { statusFilter = e.target.value; render(); } },
      ['', 'ACTIVE', 'QUEUED', 'EXPIRED', 'CANCELLED'].map(s => el('option', { value: s, selected: s === statusFilter }, s || 'all statuses'))) : null,
    el('input', { placeholder: 'store / supplier', value: search, onchange: e => { search = e.target.value.toLowerCase(); render(); } }),
  ]);
  const note = m.snapshotAvailable === false
    ? el('p', { class: 'note warn' }, 'Inventory, contracts and supplier usage are unavailable: start the server with the local profile (it adds the read-only /admin/simulator/snapshot endpoint).')
    : el('p', { class: 'note' }, 'Admin view of all teams (local server). Revenue is not profit.');
  const match = name => !search || String(name).toLowerCase().includes(search);
  let body;
  if (view === 'stores') {
    const rows = [...m.stores.values()].filter(s => (!teamFilter || s.owner === teamFilter) && match(s.name)).map(s => ({
      ...s, util: s.inventory != null && s.shelfCapacity ? s.inventory / s.shelfCapacity : null, price: s.prices?.[0] ?? null }));
    body = table([{ key: 'name', label: 'Store' }, { key: 'owner', label: 'Owner', render: r => who(r.owner) },
      { key: 'rating', label: 'Rating', num: true, render: r => fmt.d(r.rating) }, { key: 'price', label: 'Price', num: true },
      { key: 'inventory', label: 'Stock', num: true }, { key: 'shelfCapacity', label: 'Shelf', num: true },
      { key: 'util', label: 'Util', num: true, render: r => fmt.pct(r.util) }], rows,
      { sort: sorts.stores, onSort: sortBy, onRow: r => { state.selection = { store: r.name }; notify('inspector'); } });
  } else if (view === 'suppliers') {
    const rows = m.suppliers.filter(s => match(s.name)).map(s => ({ ...s, util: s.capacityPerTick ? (s.usedCapacity ?? NaN) / s.capacityPerTick : null }));
    body = table([{ key: 'name', label: 'Supplier' }, { key: 'pricePerUnit', label: 'Price', num: true },
      { key: 'capacityPerTick', label: 'Capacity/tick', num: true },
      { key: 'usedCapacity', label: 'Used', num: true, render: r => r.usedCapacity == null ? fmt.na : fmt.n(r.usedCapacity) },
      { key: 'util', label: 'Util', num: true, render: r => fmt.pct(r.util) }], rows, { sort: sorts.suppliers, onSort: sortBy });
  } else {
    const rows = m.contracts.filter(c => (!teamFilter || c.team === teamFilter) && (!statusFilter || c.status === statusFilter)
      && (match(c.storeName) || match(c.supplierName)));
    body = table([{ key: 'id', label: '#', num: true }, { key: 'team', label: 'Team', render: r => who(r.team) },
      { key: 'storeName', label: 'Store' }, { key: 'supplierName', label: 'Supplier' },
      { key: 'quantityPerTick', label: 'Qty/tick', num: true }, { key: 'offeredPrice', label: 'Offer', num: true },
      { key: 'startTick', label: 'Start', num: true }, { key: 'endTick', label: 'Expires', num: true }, { key: 'status', label: 'Status' }],
      rows, { sort: sorts.contracts, onSort: sortBy });
  }
  root.replaceChildren(head, note, el('div', { class: 'scroll' }, body));
}

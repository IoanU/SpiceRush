// Optional manual player mode for one team, using that team's own API key (memory only).
// Nothing is ever submitted automatically; every action is an explicit button press.
import { team as api } from './api.mjs';
import { state, subscribe, displayName } from './state.mjs';
import { el, fmt, toast } from './dom.mjs';

let root, key = '', me = null, suppliers = [], mine = [], status = '';
export function mountPlayer(container) { root = container; subscribe('auction', render); subscribe('market', render); render(); }

async function signIn(e) {
  e.preventDefault();
  const value = e.target.elements.key.value.trim();
  try { me = await api.me(value); key = value; e.target.reset(); await reload(); toast(`Playing as ${me.name ?? me.teamName}`); }
  catch (error) { status = error.message; render(); }
}
function signOut() { key = ''; me = null; mine = []; suppliers = []; render(); }
async function reload() {
  if (!key) return;
  const [s, sup] = await Promise.all([api.state(key), api.suppliers(key)]);
  const name = me.name ?? me.teamName;
  mine = (s.stores ?? []).filter(x => x.owner === name); suppliers = sup; render();
}
async function act(label, fn) {
  try { await fn(); status = `${label}: ok`; await reload(); } catch (error) { status = `${label}: ${error.message}`; }
  render();
}

function render() {
  if (!root) return;
  const phase = state.match.phase;
  if (!key) {
    root.replaceChildren(el('p', { class: 'note' }, 'Play one team by hand with its own API key (kept in memory only, never stored). Inspecting other panels never sends actions.'),
      el('form', { onsubmit: signIn, class: 'row' }, [el('input', { name: 'key', type: 'password', placeholder: 'team API key', autocomplete: 'off', required: true }),
        el('button', { type: 'submit' }, 'Use key')]), el('p', { class: 'error' }, status));
    return;
  }
  const name = me.name ?? me.teamName;
  const open = [...state.match.auctions.values()].filter(r => r.status === 'OPEN');
  const contracts = state.match.contracts.filter(c => c.team === name && ['ACTIVE', 'QUEUED'].includes(c.status));
  root.replaceChildren(
    el('div', { class: 'row' }, [el('b', {}, `Player: ${displayName(name)}`), el('span', { class: 'muted' }, `phase ${phase ?? '—'}`),
      el('button', { onclick: reload }, 'Refresh'), el('button', { onclick: signOut }, 'Stop playing')]),
    el('p', { class: status.includes(': ok') ? 'ok' : 'error' }, status),
    el('h3', {}, 'Auction bids'),
    phase !== 'AUCTION' ? el('p', { class: 'muted' }, 'Bidding is only possible during AUCTION.') : null,
    ...open.map(r => el('form', { class: 'row', onsubmit: e => { e.preventDefault();
      const amount = Number(e.target.elements.amount.value);
      act(`bid ${r.storeName}`, () => api.bid(key, { roundId: r.roundId, amount })); } }, [
      `${r.storeName} (high ${fmt.n(r.high)})`, el('input', { name: 'amount', type: 'number', min: 1, required: true, style: { width: '90px' } }),
      el('button', { type: 'submit', disabled: phase !== 'AUCTION' }, 'Bid')])),
    el('h3', {}, `My stores (${mine.length})`),
    ...mine.map(s => el('form', { class: 'row', onsubmit: e => { e.preventDefault();
      act(`price ${s.name}`, () => api.price(key, s.id, { productCategory: 'PRODUCE', qualityTier: 'STANDARD', price: Number(e.target.elements.price.value) })); } }, [
      `${s.name} · rating ${fmt.d(s.rating)} · price ${s.pricing?.map(p => p.price).join(', ') || '—'}`,
      el('input', { name: 'price', type: 'number', min: 1, required: true, style: { width: '70px' } }),
      el('button', { type: 'submit', disabled: phase !== 'PLAYING' }, 'Set price')])),
    el('h3', {}, 'New supplier contract'),
    el('form', { class: 'form-grid', onsubmit: e => { e.preventDefault(); const f = e.target.elements;
      act('contract', () => api.contract(key, { supplierId: Number(f.supplier.value), storeId: Number(f.store.value),
        productCategory: 'PRODUCE', qualityTier: 'STANDARD', quantityPerTick: Number(f.qty.value),
        offeredPrice: Number(f.offer.value), durationTicks: Number(f.dur.value) })); } }, [
      el('label', {}, ['Supplier', el('select', { name: 'supplier' }, suppliers.map(s => el('option', { value: s.id }, `${s.name} (${s.pricePerUnit})`)))]),
      el('label', {}, ['Store', el('select', { name: 'store' }, mine.map(s => el('option', { value: s.id }, s.name)))]),
      el('label', {}, ['Qty / tick', el('input', { name: 'qty', type: 'number', min: 1, required: true })]),
      el('label', {}, ['Offered price', el('input', { name: 'offer', type: 'number', min: 1, required: true })]),
      el('label', {}, ['Duration (ticks)', el('input', { name: 'dur', type: 'number', min: 1, required: true })]),
      el('label', {}, [' ', el('button', { type: 'submit', disabled: phase !== 'PLAYING' || !mine.length }, 'Submit contract')])]),
    el('h3', {}, `My contracts (${contracts.length})`),
    ...contracts.map(c => el('div', { class: 'row' }, [`#${c.id} ${c.supplierName} → ${c.storeName} · ${c.quantityPerTick}/tick @ ${c.offeredPrice} · ${c.status} · ends t${c.endTick}`,
      el('button', { onclick: () => act(`cancel #${c.id}`, () => api.cancelContract(key, c.id)) }, 'Cancel')])),
  );
}

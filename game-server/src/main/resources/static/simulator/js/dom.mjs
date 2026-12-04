// Small DOM + formatting helpers (no framework).
export function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs ?? {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
    else if (k === 'class') node.className = v;
    else if (k === 'style' && typeof v === 'object') Object.assign(node.style, v);
    else if (k in node && k !== 'list') { try { node[k] = v; } catch { node.setAttribute(k, v); } }
    else node.setAttribute(k, v === true ? '' : v);
  }
  for (const c of [].concat(children)) if (c !== null && c !== undefined && c !== false)
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return node;
}
const nf = new Intl.NumberFormat('en-US');
export const fmt = {
  n: v => (v === null || v === undefined || !Number.isFinite(Number(v))) ? '—' : nf.format(Math.round(Number(v))),
  d: (v, k = 2) => (v === null || v === undefined || !Number.isFinite(Number(v))) ? '—' : Number(v).toFixed(k),
  pct: v => (v === null || v === undefined || !Number.isFinite(v)) ? '—' : (v * 100).toFixed(0) + '%',
  duration: s => s == null ? '—' : s < 90 ? `${Math.round(s)} s` : `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`,
  time: t => new Date(t).toLocaleTimeString(),
  na: 'unavailable',
};
export function toast(message) {
  const node = el('div', { style: { position: 'fixed', bottom: '16px', left: '50%', transform: 'translateX(-50%)',
    background: '#2a2416', border: '1px solid #e2b25a', padding: '6px 12px', borderRadius: '4px', zIndex: 99 } }, message);
  document.body.append(node); setTimeout(() => node.remove(), 3500);
}
export async function copy(text) {
  try { await navigator.clipboard.writeText(text); toast('Copied'); } catch { toast('Copy failed — select the text manually'); }
}
/** Sortable table: columns [{key,label,num,render}], rows objects. */
export function table(columns, rows, { sort, onSort, onRow } = {}) {
  const sorted = sort ? [...rows].sort((a, b) => {
    const x = a[sort.key], y = b[sort.key];
    const r = (x ?? -Infinity) > (y ?? -Infinity) ? 1 : (x ?? -Infinity) < (y ?? -Infinity) ? -1 : 0;
    return sort.dir === 'asc' ? r : -r; }) : rows;
  return el('table', {}, [
    el('thead', {}, el('tr', {}, columns.map(c => el('th', { class: c.num ? 'num' : '', onclick: () => onSort?.(c.key) },
      c.label + (sort?.key === c.key ? (sort.dir === 'asc' ? ' ▲' : ' ▼') : ''))))),
    el('tbody', {}, sorted.map(r => el('tr', { onclick: onRow ? () => onRow(r) : undefined },
      columns.map(c => el('td', { class: c.num ? 'num' : '' }, c.render ? c.render(r) : (c.num ? fmt.n(r[c.key]) : (r[c.key] ?? '—'))))))),
  ]);
}

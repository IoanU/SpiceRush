// DOM + formatting helpers.
import { colorOf, symbolOf, shortName } from './colors.mjs';

export function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs ?? {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
    else if (k === 'class') node.className = v;
    else if (k === 'style' && typeof v === 'object') Object.assign(node.style, v);
    else if (k in node) node[k] = v;
    else node.setAttribute(k, v === true ? '' : v);
  }
  for (const c of [].concat(children)) if (c !== null && c !== undefined && c !== false)
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return node;
}

const nf = new Intl.NumberFormat('en-US');
const ok = v => v !== null && v !== undefined && Number.isFinite(Number(v));
export const fmt = {
  n: v => ok(v) ? nf.format(Math.round(Number(v))) : '—',
  d: (v, k = 2) => ok(v) ? Number(v).toFixed(k) : '—',
  signed: v => ok(v) ? (v > 0 ? '+' : v < 0 ? '−' : '±') + nf.format(Math.abs(Math.round(v))) : '—',
  duration: s => s == null ? '—' : s < 90 ? `${Math.round(s)} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1)} h`,
};

/** Team identity: colored chip with the team's letter + its short name. */
export function teamChip(team, { big = false } = {}) {
  return el('span', { class: 'team' + (big ? ' big' : '') }, [
    el('span', { class: 'chip', style: { background: colorOf(team) } }, symbolOf(team)),
    el('span', { class: 'tname' }, shortName(team))]);
}

export function toast(message) {
  const node = el('div', { class: 'toast' }, message);
  document.body.append(node);
  setTimeout(() => node.remove(), 4000);
}

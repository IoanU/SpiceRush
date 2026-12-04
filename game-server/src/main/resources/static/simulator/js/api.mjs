// HTTP client for the Simulation Dashboard. Credentials live only in memory (never URLs, storage or logs).
const credentials = { admin: '' };
const listeners = new Set();
let seq = 0;

export function setAdminSecret(secret) { credentials.admin = String(secret || ''); }
export function hasAdminSecret() { return credentials.admin !== ''; }
export function adminHeaders() { return { 'X-Admin-Secret': credentials.admin }; }
/** Subscribe to every request/response made by the dashboard (for the event inspector). */
export function onHttp(listener) { listeners.add(listener); return () => listeners.delete(listener); }

export class ApiError extends Error {
  constructor(status, message, body) { super(message); this.status = status; this.body = body; }
}

const REDACT = /(api[-_ ]?key|secret|authorization)/i;
export function redact(value) {
  if (Array.isArray(value)) return value.map(redact);
  if (value && typeof value === 'object')
    return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, REDACT.test(k) ? '<redacted>' : redact(v)]));
  return value;
}

async function request(method, path, { body, auth = 'admin', apiKey, quiet = false } = {}) {
  const headers = { Accept: 'application/json' };
  if (auth === 'admin') Object.assign(headers, adminHeaders());
  if (auth === 'team') headers['X-Api-Key'] = apiKey;
  let payload;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }
  const id = ++seq, started = performance.now();
  let response, text = '', data = null;
  try {
    response = await fetch(path, { method, headers, body: payload, cache: 'no-store', credentials: 'same-origin' });
    text = await response.text();
    try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  } catch (error) {
    emit({ id, method, path, status: 0, ms: performance.now() - started, error: String(error), quiet });
    throw new ApiError(0, `${method} ${path}: network error`, null);
  }
  emit({ id, method, path, status: response.status, ms: performance.now() - started, quiet,
    request: body instanceof FormData ? '<file upload>' : redact(body), response: redact(data) });
  if (!response.ok) {
    const message = (data && typeof data === 'object' && (data.error || data.message)) || text || response.statusText;
    throw new ApiError(response.status, `${method} ${path} → ${response.status}: ${message}`, data);
  }
  return data;
}
function emit(entry) { for (const l of listeners) { try { l(entry); } catch { /* inspector errors never break calls */ } } }

export const admin = {
  status: () => request('GET', '/admin/status', { quiet: true }),
  teams: () => request('GET', '/admin/teams'),
  maps: () => request('GET', '/admin/maps'),
  mapConfiguration: id => request('GET', `/admin/map/${id}/configuration`),
  lobby: () => request('GET', '/admin/lobby', { quiet: true }),
  games: () => request('GET', '/admin/games'),
  init: body => request('POST', '/admin/game/init', { body }),
  publish: id => request('POST', `/admin/game/${id}/publish`),
  startAuction: id => request('POST', `/admin/game/${id}/start-auction`),
  cancel: id => request('POST', `/admin/game/${id}/cancel`),
  gameStatus: id => request('GET', `/admin/game/${id}/status`, { quiet: true }),
  results: id => request('GET', `/admin/game/${id}/results`),
  resetKey: id => request('POST', `/admin/teams/${id}/reset-key`),
  state: () => request('GET', '/game/state', { quiet: true }),
  map: () => request('GET', '/game/map'),
  store: id => request('GET', `/stores/${id}`),
  suppliers: () => request('GET', '/suppliers', { quiet: true }),
  supplierLinks: () => request('GET', '/admin/supplier-links', { quiet: true }),
  snapshot: () => request('GET', '/admin/simulator/snapshot', { quiet: true }),
  seats: count => request('POST', '/admin/simulator/seats', { body: { count } }),
  catalog: () => request('GET', '/admin/simulator/bots/catalog'),
  bots: () => request('GET', '/admin/simulator/bots', { quiet: true }),
  launch: seats => request('POST', '/admin/simulator/bots/launch', { body: { seats } }),
  stopBots: () => request('POST', '/admin/simulator/bots/stop'),
  botLog: teamId => request('GET', `/admin/simulator/bots/${teamId}/log`, { quiet: true }),
  clock: body => body ? request('POST', '/admin/simulator/clock', { body }) : request('GET', '/admin/simulator/clock', { quiet: true }),
  importMaps: () => request('POST', '/admin/simulator/maps/import'),
  verify: async () => { await request('GET', '/admin/status'); return true; },
};

export const team = {
  me: key => request('GET', '/teams/me', { auth: 'team', apiKey: key }),
  state: key => request('GET', '/game/state', { auth: 'team', apiKey: key }),
  suppliers: key => request('GET', '/suppliers', { auth: 'team', apiKey: key }),
  store: (key, id) => request('GET', `/stores/${id}`, { auth: 'team', apiKey: key }),
  bid: (key, body) => request('POST', '/auction/bid', { auth: 'team', apiKey: key, body }),
  price: (key, storeId, body) => request('PUT', `/stores/${storeId}/pricing`, { auth: 'team', apiKey: key, body }),
  contract: (key, body) => request('POST', '/contracts', { auth: 'team', apiKey: key, body }),
  cancelContract: (key, id) => request('DELETE', `/contracts/${id}`, { auth: 'team', apiKey: key }),
};

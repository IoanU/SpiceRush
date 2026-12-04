// HTTP client. The admin secret lives only in memory (never in URLs, storage or logs).
let secret = '';

export function setAdminSecret(value) { secret = String(value || ''); }
export function adminHeaders() { return { 'X-Admin-Secret': secret }; }

export class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

async function request(method, path, body) {
  const headers = { Accept: 'application/json', ...adminHeaders() };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  let response;
  try {
    response = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), cache: 'no-store' });
  } catch {
    throw new ApiError(0, `${method} ${path}: server unreachable`);
  }
  const text = await response.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!response.ok) {
    const message = (data && typeof data === 'object' && (data.error || data.message)) || text || response.statusText;
    throw new ApiError(response.status, message);
  }
  return data;
}
const get = path => request('GET', path);
const post = (path, body) => request('POST', path, body);

export const admin = {
  verify: () => get('/admin/status'),
  games: () => get('/admin/games'),
  maps: () => get('/admin/maps'),
  lobby: () => get('/admin/lobby'),
  state: () => get('/game/state'),
  map: () => get('/game/map'),
  init: body => post('/admin/game/init', body),
  publish: id => post(`/admin/game/${id}/publish`),
  startAuction: id => post(`/admin/game/${id}/start-auction`),
  cancel: id => post(`/admin/game/${id}/cancel`),
  gameStatus: id => get(`/admin/game/${id}/status`),
  results: id => get(`/admin/game/${id}/results`),
  snapshot: () => get('/admin/simulator/snapshot'),
  seats: count => post('/admin/simulator/seats', { count }),
  catalog: () => get('/admin/simulator/bots/catalog'),
  bots: () => get('/admin/simulator/bots'),
  launch: seats => post('/admin/simulator/bots/launch', { seats }),
  stopBots: () => post('/admin/simulator/bots/stop'),
  botLog: teamId => get(`/admin/simulator/bots/${teamId}/log`),
  clock: body => body ? post('/admin/simulator/clock', body) : get('/admin/simulator/clock'),
  importMaps: () => post('/admin/simulator/maps/import'),
};

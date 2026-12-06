// How a bot is named everywhere on the page: "(GOAT)" after Zoo aggressive, the strongest rival in every test so far,
// and "★ " before the model under test (chosen in "New simulation", kept in exports).
import { state } from './state.mjs';

export const GOAT_ID = 'zoo_aggressive';

/** b: {bot: catalog id, label, star?, goat?} (live rows carry the id; imported rows carry the flags). */
export function botName(b, star = state.match?.star) {
  if (!b) return '—';
  const goat = b.goat ?? (b.bot === GOAT_ID || /^zoo aggressive$/i.test(b.label ?? ''));
  const starred = b.star ?? (star != null && b.bot === star);
  return `${starred ? '★ ' : ''}${b.label ?? b.bot ?? '?'}${goat ? ' (GOAT)' : ''}`;
}

/**
 * A field around the model under test: `star` x starCount, the GOAT x goatCount, the other seats drawn at random
 * from the available catalog (any bot except those two). rand: () => [0, 1).
 */
export function randomField(ids, star, { seats = 20, starCount = 4, goatCount = 4, rand = Math.random } = {}) {
  const counts = {};
  if (star) counts[star] = starCount;
  if (ids.includes(GOAT_ID)) counts[GOAT_ID] = goatCount;
  const pool = ids.filter(id => id !== star && id !== GOAT_ID);
  let left = seats - Object.values(counts).reduce((a, b) => a + b, 0);
  while (left-- > 0 && pool.length) {
    const id = pool[Math.floor(rand() * pool.length)];
    counts[id] = (counts[id] ?? 0) + 1;
  }
  return counts;
}

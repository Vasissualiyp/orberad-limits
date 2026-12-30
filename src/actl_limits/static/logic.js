// The rules of the chat banner: pure, unit-tested with node.
// limits: {kind: {five_hour, seven_day, month?: {used_percentage, resets_at (epoch s)}, error?}}; now in ms.
export const TOOLS = { claude: 'Claude Code', codex: 'Codex', opencode: 'opencode' };
const WORD = { five_hour: '5-hour', seven_day: 'weekly', month: 'monthly' };
const WINDOWS = ['five_hour', 'seven_day', 'month'];
const live = (w, now) =>
  w && w.used_percentage != null && !(w.resets_at && w.resets_at * 1000 <= now);

/** '11h 06m' / '8d 2h' / '59m' for seconds. */
export function left(sec) {
  const s = Math.max(0, Math.floor(sec));
  if (s >= 86400) return `${Math.floor(s / 86400)}d ${Math.floor((s % 86400) / 3600)}h`;
  if (s >= 3600)
    return `${Math.floor(s / 3600)}h ${String(Math.floor((s % 3600) / 60)).padStart(2, '0')}m`;
  return `${Math.max(1, Math.floor(s / 60))}m`;
}

/** The exhausted window of a harness that has not reset yet: {window, reset (ms)} or null (exhausted in python). */
export function depleted(kind, limits, now) {
  const d = (limits || {})[kind];
  if (!d) return null;
  let best = null;
  for (const name of WINDOWS) {
    const w = d[name];
    if (!live(w, now) || !w.resets_at) continue;
    const p = +w.used_percentage;
    if (p >= 100 || (name === 'five_hour' && p >= 99)) {
      const reset = w.resets_at * 1000;
      if (!best || reset > best.reset) best = { window: name, reset };
    }
  }
  return best;
}

/** Warnings for `kind`: every window at >= 75 % ("codex is at 81% of its weekly window, resets in 1d 7h"). */
export function limitWarnings(kind, limits, now) {
  const d = (limits || {})[kind];
  if (!d) return [];
  const out = [];
  for (const name of WINDOWS) {
    const w = d[name];
    if (!live(w, now)) continue;
    const p = +w.used_percentage;
    if (p >= 75)
      out.push(
        `${kind} is at ${Math.round(p)}% of its ${WORD[name]} window` +
          (w.resets_at ? `, resets in ${left(w.resets_at - now / 1000)}` : ''),
      );
  }
  if (d.error) out.push(`${kind} limits are unavailable: the numbers may be old`);
  return out;
}

/** The fullest window at or above `warnAt` that has not reset: {window, pct, reset (ms or null)} or null. */
function nearest(d, now, warnAt) {
  let best = null;
  for (const name of WINDOWS) {
    const w = d?.[name];
    if (!live(w, now) || +w.used_percentage < warnAt) continue;
    if (!best || +w.used_percentage > best.pct)
      best = {
        window: name,
        pct: +w.used_percentage,
        reset: w.resets_at ? w.resets_at * 1000 : null,
      };
  }
  return best;
}

const resets = (reset, now) => (reset ? ` · resets in ${left((reset - now) / 1000)}` : '');

/** The banner of a chat: the harness has run out (tone error), or is near its limit (tone warn). */
export function bannerFor(card, limits, now, warnAt = 90) {
  if (!card || card.sub || !Object.hasOwn(TOOLS, card.kind)) return null;
  const name = TOOLS[card.kind];
  const dep = depleted(card.kind, limits, now);
  if (card.state === 'limited' || dep) {
    const reset = dep ? dep.reset : null;
    const text =
      `${name} is out of its ${dep ? WORD[dep.window] + ' ' : ''}usage limit` + resets(reset, now);
    return { kind: card.kind, tone: 'error', reset, text };
  }
  const near = nearest((limits || {})[card.kind], now, warnAt);
  if (!near) return null;
  const text =
    `${name} is at ${Math.round(near.pct)}% of its ${WORD[near.window]} window` +
    resets(near.reset, now);
  return { kind: card.kind, tone: 'warn', reset: near.reset, text };
}

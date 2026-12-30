// Usage gauges per harness: two concentric rings filling clockwise from the top. Outer = the session (5-hour) window,
// inner = the weekly window (the monthly one when the tool has only a month); the number inside is the time until the
// session resets (H:MM). Amber from 75 %, red from the warning level, plus a "!" / "!!" mark so the warning does not
// rely on colour. The pure part (mapping, formatting) is unit tested with node; the DOM part updates in place so fills
// animate and the countdown ticks cheaply.
export const INNER = { claude: 'seven_day', codex: 'seven_day', opencode: 'month' };
export const INNER_LABEL = { seven_day: 'week', month: 'month' };
export const HUE = {
  claude: 'var(--limits-claude)',
  codex: 'var(--limits-codex)',
  opencode: 'var(--limits-opencode)',
};
export const WARM_AT = 75;
export const WARN_AT = 90;
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
export const level = (p, warnAt = WARN_AT) =>
  p == null ? 'none' : p >= warnAt ? 'hot' : p >= WARM_AT ? 'warm' : 'ok';
/** Arc for a percentage on a ring drawn with pathLength=100: dash + gap always sum to 100 (no seam). */
export function arc(pct) {
  if (pct == null || !Number.isFinite(+pct)) return { dash: '0 100', pct: null };
  const v = +clamp(+pct, 0, 100).toFixed(2);
  return { dash: `${v} ${+(100 - v).toFixed(2)}`, pct: v };
}
/** Seconds -> 'H:MM' (hours may exceed 24); due or past -> 'now'; unknown -> '–'. */
export function hmm(sec) {
  if (sec == null || !Number.isFinite(sec)) return '–';
  if (sec <= 0) return 'now';
  const m = Math.ceil(sec / 60),
    hh = Math.floor(m / 60),
    mm = m % 60;
  return `${hh}:${String(mm).padStart(2, '0')}`;
}
export const OLD_AFTER = 1800; // seconds without a refresh of the limits file before the caption says so (a statusline heartbeat is 5 min)
/** "3h", "40m", "2d" for an age in seconds. */
export function ageWord(sec) {
  if (sec == null || !Number.isFinite(sec) || sec < 0) return '';
  return sec >= 86400
    ? Math.floor(sec / 86400) + 'd'
    : sec >= 3600
      ? Math.floor(sec / 3600) + 'h'
      : Math.max(1, Math.floor(sec / 60)) + 'm';
}
/** The next `limits` payload applied over the previous one: a harness that had data keeps its last windows when an update
 *  lacks it — the harness is absent (a host that dropped out, a null or empty payload) OR the update carries the harness
 *  without any window (an error/checked-only heartbeat). Marked `kept`, so a ring never vanishes; fresh windows replace it. */
export function keepLimits(prev, next, nowMs = Date.now()) {
  const out = {};
  const n = next && typeof next === 'object' ? next : {};
  const windows = (v) => !!(v && (v.five_hour || v.seven_day || v.month));
  for (const k of Object.keys(n)) {
    const v = n[k];
    if (!v) continue;
    const had = !!(prev && prev[k] && windows(prev[k]));
    if (!(windows(v) || !had)) {
      out[k] = { ...prev[k], ...v, kept: true }; // keep the numbers, take the new note
      continue;
    }
    // Windows are reported independently (the freshest host's file may carry only the week): a window the update lacks keeps its
    // last value until that window resets, so the outer ring never empties between two payloads. Fresh windows replace it.
    let o = v;
    if (had)
      for (const w of ['five_hour', 'seven_day', 'month']) {
        const pw = prev[k][w];
        if (!v[w] && pw && pw.resets_at && pw.resets_at * 1000 > nowMs)
          o = { ...o, [w]: pw, kept: true };
      }
    out[k] = o;
  }
  for (const k of Object.keys(prev || {}))
    if (!out[k] && prev[k]) out[k] = { ...prev[k], kept: true };
  return out;
}
/** The caption for a gauge: '' when fresh, else why it is dim. */
export function noteOf(d, g, nowMs, oldAfter = OLD_AFTER) {
  if (!d) return 'no data';
  if (d.error && !g.outer.pct && g.outer.pct !== 0) return 'unavailable';
  if (!d.five_hour && !d.month) return 'no session data';
  if (g.reset && g.reset <= nowMs) return 'reset due';
  const age = d.ts ? nowMs / 1000 - d.ts : null;
  if (d.error) return 'stale';
  if (age != null && age > oldAfter) return 'stale ' + ageWord(age);
  if (d.kept) return 'stale';
  return '';
}
/** The gauge for one harness from `limits[kind]` ({five_hour, seven_day, month: {used_percentage, resets_at}, error}). */
export function gaugeData(kind, d, nowMs, { warnAt = WARN_AT, oldAfter = OLD_AFTER } = {}) {
  const w = d || {},
    o = w.five_hour || null,
    own = INNER[kind] || 'seven_day',
    ik = !w[own] && w.month ? 'month' : own,
    i = w[ik] || null;
  const op = o ? +o.used_percentage : null,
    ip = i ? +i.used_percentage : null;
  const reset = o && Number.isFinite(+o.resets_at) && +o.resets_at > 0 ? +o.resets_at * 1000 : null;
  const stale = !d || !!w.error || (!o && !w.month);
  const left = reset == null ? null : (reset - nowMs) / 1000;
  const worst = Math.max(op ?? -1, ip ?? -1),
    lv = level(worst < 0 ? null : worst, warnAt);
  const note = noteOf(d, { outer: arc(op), reset }, nowMs, oldAfter);
  const pc = (p) => (p == null ? 'unknown' : Math.round(p) + '%');
  const aria = `${kind}: session ${pc(op)}${reset && Number.isFinite(new Date(reset).getTime()) ? ', resets ' + new Date(reset).toISOString().slice(11, 16) + ' UTC' : ''}, ${INNER_LABEL[ik]} ${pc(ip)}${stale ? ' (stale)' : ''}${note && !stale ? ' (' + note + ')' : ''}`;
  return {
    kind,
    outer: arc(op),
    inner: arc(ip),
    outerLevel: level(op, warnAt),
    innerLevel: level(ip, warnAt),
    level: lv,
    time: stale ? '–' : hmm(left),
    reset,
    stale,
    note,
    old: !!note,
    aria,
    innerKey: ik,
    mark: lv === 'hot' ? '!!' : lv === 'warm' ? '!' : '',
  };
}

const NS = 'http://www.w3.org/2000/svg';
const sv = (tag, a) => {
  const e = document.createElementNS(NS, tag);
  for (const k in a) e.setAttribute(k, a[k]);
  return e;
};
/** A gauge element; `mini` drops the countdown text (status chips). Call updateGauge to change it in place. */
export function gaugeEl(kind, { mini = false } = {}) {
  const svg = sv('svg', {
    viewBox: '-24 -24 48 48',
    class: 'gauge' + (mini ? ' mini' : ''),
    'aria-hidden': mini ? 'true' : 'false',
    role: mini ? 'presentation' : 'img',
  });
  svg.style.setProperty('--hue', HUE[kind] || 'var(--muted)');
  const ring = (r, cls) => {
    const g = sv('g', { class: cls, transform: 'rotate(-90)' });
    g.append(
      sv('circle', { r, class: 'gg-trk' }),
      sv('circle', { r, class: 'gg-fill', pathLength: 100, 'stroke-dasharray': '0 100' }),
    );
    return g;
  };
  svg.append(ring(20, 'gout'), ring(13.5, 'gin'));
  if (!mini) {
    const t = sv('text', { class: 'gtime', y: 0.5 });
    t.textContent = '–';
    const m = sv('text', { class: 'gmark', x: 20, y: -17 });
    svg.append(t, m);
  }
  svg.dataset.kind = kind;
  return svg;
}
export function updateGauge(svg, g) {
  const [o, i] = svg.querySelectorAll('.gg-fill');
  o.setAttribute('stroke-dasharray', g.outer.dash);
  i.setAttribute('stroke-dasharray', g.inner.dash);
  svg.setAttribute(
    'class',
    `gauge${svg.classList.contains('mini') ? ' mini' : ''} lv-${g.level} o-${g.outerLevel} i-${g.innerLevel}${g.stale ? ' stale' : ''}${g.old ? ' old' : ''}`,
  );
  if (svg.getAttribute('role') === 'img') svg.setAttribute('aria-label', g.aria);
  const t = svg.querySelector('.gtime');
  if (t) {
    t.textContent = g.time;
    t.classList.toggle('long', g.time.length > 4);
  }
  const m = svg.querySelector('.gmark');
  if (m) m.textContent = g.mark;
  if (g.reset) svg.dataset.reset = String(g.reset);
  else delete svg.dataset.reset;
  const title = svg.querySelector('title') || svg.appendChild(sv('title', {}));
  title.textContent = g.aria;
}
/** Countdown only: every 30 s, no re-render. */
export function tickGauges(nowMs) {
  for (const svg of document.querySelectorAll('.gauge[data-reset]')) {
    const t = svg.querySelector('.gtime');
    if (!t || svg.classList.contains('stale')) continue;
    t.textContent = hmm((+svg.dataset.reset - nowMs) / 1000);
  }
}

// The cards of the Limits page: one per tool, with its ring gauge and a meter per window.
import { clear, fmtWhen, h } from './dom.js';
import { ageWord, gaugeData, gaugeEl, level, updateGauge } from './gauge.js';
import { left, TOOLS } from './logic.js';

export const WINDOWS = [
  ['five_hour', '5h', '5-hour window'],
  ['seven_day', 'wk', '7-day window'],
  ['month', 'mo', 'Monthly window'],
];
export const KINDS = Object.keys(TOOLS);
const rel = (epoch, now) => {
  const d = epoch * 1000 - now;
  return d <= 0 ? 'reset due' : 'resets in ' + left(d / 1000);
};
export const windows = (d) => WINDOWS.filter(([k]) => d && d[k]);

/** The numbers with every window whose reset has passed at 0 %: what was used counts no more. */
export function settled(d, now) {
  const out = { ...d };
  for (const [k] of windows(d))
    if (d[k].resets_at * 1000 <= now) out[k] = { ...d[k], used_percentage: 0 };
  return out;
}

/** The gauge's numbers of a tool, by the settings of the snapshot. */
export const measure = (kind, d, now, snap) =>
  gaugeData(kind, settled(d, now), now, { warnAt: snap.warn_at, oldAfter: snap.stale_s });

export function gauge(kind, d, now, snap, opts) {
  const g = gaugeEl(kind, opts);
  updateGauge(g, measure(kind, d, now, snap));
  return g;
}

function meter(kind, [key, , label], d, now, warnAt) {
  const w = d[key];
  const pct = Math.max(0, Math.min(100, w.used_percentage));
  const past = w.resets_at * 1000 <= now;
  const used = past ? 0 : pct;
  const lv = level(used, warnAt);
  const fill = h('div', { class: 'bar-fill' + (lv === 'ok' ? '' : ' ' + lv) });
  fill.style.setProperty('width', used + '%');
  const mark = lv === 'hot' ? ' !!' : lv === 'warm' ? ' !' : '';
  return h(
    'div',
    { class: 'meter', 'data-window': key },
    h(
      'div',
      { class: 'mrow' },
      h('span', { text: label }),
      h('b', { text: past ? 'reset' : Math.round(pct) + '%' + mark }),
      h('span', {
        class: 'muted',
        text: w.resets_at ? `${rel(w.resets_at, now)} · ${fmtWhen(w.resets_at, now)}` : '',
      }),
    ),
    h(
      'div',
      {
        class: 'bar-track',
        role: 'progressbar',
        'aria-valuenow': Math.round(used),
        'aria-valuemin': '0',
        'aria-valuemax': '100',
        'aria-label': `${TOOLS[kind]} ${label}`,
      },
      fill,
    ),
  );
}

function card(kind, d, now, snap) {
  const age = now / 1000 - d.ts;
  const via = d.host && d.host !== snap.host ? `via ${d.host}` : '';
  const old = d.ts && age > snap.stale_s ? `${ageWord(age)} old` : '';
  const caption = [via, old, d.reached ? 'limit reached' : ''].filter(Boolean).join(' · ');
  return h(
    'div',
    { class: 'lim-card', 'data-kind': kind, 'data-testid': `limits-card-${kind}` },
    h(
      'div',
      { class: 'lim-top' },
      h(
        'div',
        null,
        h('h2', { class: 'lim-h', text: TOOLS[kind] }),
        h('small', { class: 'muted', text: caption }),
      ),
      gauge(kind, d, now, snap),
    ),
    d.error
      ? h('div', {
          class: 'muted lim-err',
          text: windows(d).length
            ? `Usage endpoint unavailable (${d.error}); showing last data.`
            : `Usage endpoint unavailable (${d.error}).`,
        })
      : null,
    windows(d).map((w) => meter(kind, w, d, now, snap.warn_at)),
  );
}

export const EMPTY =
  'No limit data yet. Claude Code needs the status line recorder: run orberad limits statusline install.';

/** Draw the cards of a snapshot into `el`. */
export function drawCards(el, snap, now) {
  if (!snap) return clear(el, h('div', { class: 'empty muted', text: 'Loading…' }));
  const kinds = KINDS.filter((k) => snap.limits[k]);
  if (!kinds.length)
    return clear(
      el,
      h('div', { class: 'empty muted', 'data-testid': 'limits-empty', text: EMPTY }),
    );
  return clear(
    el,
    kinds.map((k) => card(k, snap.limits[k], now, snap)),
  );
}

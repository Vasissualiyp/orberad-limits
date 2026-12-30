// The status place: a mini gauge per tool, at the foot of the icon rail; on a phone a thin bar, and only for a
// tool that is warm or hot, so that it takes no room otherwise. A press opens the Limits page.
import { gauge, KINDS, measure, settled, windows } from './cards.js';
import { h } from './dom.js';
import { level } from './gauge.js';
import { TOOLS } from './logic.js';

/** What a chip says of one tool: its windows' percents, the passed ones as 'reset'. */
export function chipText(d, now) {
  return windows(d)
    .map(
      ([k, short]) =>
        `${short} ${d[k].resets_at * 1000 <= now ? 'reset' : Math.round(d[k].used_percentage) + '%'}`,
    )
    .join(' ');
}

/** Whether any window of a tool that has not reset is at the warm level or above. */
export function warm(d, now, warnAt) {
  const s = settled(d, now);
  return windows(s).some(([k]) => level(s[k].used_percentage, warnAt) !== 'ok');
}

export function mountChips(el, ctx, data) {
  const box = h('div', { class: 'limits-chips', 'data-testid': 'limits-chips' });
  box.hidden = true;
  el.append(box);
  const draw = (snap) => {
    const now = data.now();
    const kinds = KINDS.filter(
      (k) =>
        windows(snap.limits[k]).length && (!ctx.phone || warm(snap.limits[k], now, snap.warn_at)),
    );
    box.hidden = !kinds.length;
    box.replaceChildren(
      ...kinds.map((kind) => {
        const d = snap.limits[kind];
        const g = measure(kind, d, now, snap);
        const name = `${TOOLS[kind]}: ${chipText(d, now)}`;
        const open = () => ctx.sdk.nav.go('/app/x/limits');
        return h(
          'button',
          {
            type: 'button',
            class: `lim-chip lv-${g.level}`,
            'data-kind': kind,
            title: name,
            'aria-label': `${name}. Open limits`,
            onclick: open,
          },
          gauge(kind, d, now, snap, { mini: true }),
          h('span', { text: ctx.phone ? `${TOOLS[kind]} ${chipText(d, now)}` : g.mark }),
        );
      }),
    );
  };
  const stop = data.subscribe(draw);
  return {
    update() {},
    destroy() {
      stop();
      box.remove();
    },
  };
}

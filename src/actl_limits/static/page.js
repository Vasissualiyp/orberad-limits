// The Limits page: the cards of the tools, and below them the usage of the agents.
import { drawCards } from './cards.js';
import { clear, fmtWorking, h } from './dom.js';

const SINCE = ['1d', '7d', '30d'];
const BY = ['agent', 'group', 'host', 'project', 'kind'];
const HEADS = ['agents', '≈ cost', 'tokens out', 'working', 'turns'];

function table(by, found) {
  const cells = (row) => [
    row.agents,
    row.cost_usd == null ? '–' : '$' + Number(row.cost_usd).toFixed(2),
    row.tokens_out >= 1000 ? Math.round(row.tokens_out / 1000) + 'k' : row.tokens_out,
    fmtWorking(row.working_s),
    row.turns,
  ];
  const line = (name, row, attrs) =>
    h(
      'tr',
      attrs,
      h('td', { text: name, title: row.ref }),
      cells(row).map((c, i) => h('td', { text: c, 'data-label': HEADS[i] })),
    );
  return h(
    'table',
    { class: 'lm-tbl' },
    h(
      'thead',
      null,
      h(
        'tr',
        null,
        [by, ...HEADS].map((x) => h('th', { text: x })),
      ),
    ),
    h(
      'tbody',
      null,
      found.rows.map((row) => line(row.group || '–', row, { 'data-testid': 'limits-usage-row' })),
    ),
    h('tfoot', null, line('total', found.total)),
  );
}

export function createPage(data, sdk) {
  return (el) => {
    const state = { since: '7d', by: 'agent', asked: 0 };
    const cards = h('div', { class: 'lim-cards' });
    const body = h('div', { class: 'usage', 'data-testid': 'limits-usage' });

    const load = async () => {
      const asked = ++state.asked;
      try {
        const found = await sdk.api.get('/api/x/limits/usage', {
          since: state.since,
          by: state.by,
        });
        if (asked !== state.asked) return;
        const down = found.hosts_down.map((host) =>
          h('div', { class: 'muted', text: `${host} did not answer` }),
        );
        clear(
          body,
          found.rows.length
            ? table(state.by, found)
            : h('div', { class: 'empty muted', text: 'No usage recorded.' }),
          down,
        );
      } catch (error) {
        if (asked === state.asked)
          clear(
            body,
            h('div', { class: 'empty muted', text: 'Usage unavailable: ' + error.message }),
          );
      }
    };
    const seg = (name, options) =>
      h(
        'div',
        { class: 'lm-seg', role: 'group', 'aria-label': name },
        options.map((option) =>
          h('button', {
            type: 'button',
            text: option,
            'aria-pressed': String(state[name] === option),
            onclick: (event) => {
              state[name] = option;
              for (const b of event.currentTarget.parentNode.children)
                b.setAttribute('aria-pressed', String(b === event.currentTarget));
              load();
            },
          }),
        ),
      );

    const root = h(
      'div',
      { class: 'limits-page' },
      cards,
      h('h2', { class: 'lim-h', text: 'Usage' }),
      h('div', { class: 'lm-bar' }, seg('since', SINCE), seg('by', BY)),
      body,
    );
    el.append(root);
    const stop = data.subscribe((snap) => drawCards(cards, snap, data.now()));
    drawCards(cards, data.latest(), data.now());
    data.load();
    load();
    return {
      update() {},
      focus() {},
      destroy() {
        stop();
        root.remove();
      },
    };
  };
}

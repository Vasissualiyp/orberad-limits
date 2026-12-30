// The warning of a chat whose harness is at or near its limit. An empty element is not shown.
import { h } from './dom.js';
import { bannerFor } from './logic.js';

export function mountBanner(el, data) {
  let card = null;
  let said = '';
  const draw = () => {
    const snap = data.latest();
    const found = snap ? bannerFor(card, snap.limits, data.now(), snap.warn_at) : null;
    const key = found ? found.tone + found.text : '';
    if (key === said) return;
    said = key;
    el.replaceChildren();
    if (!found) return;
    const word = found.tone === 'error' ? 'error' : 'limited';
    el.append(
      h(
        'div',
        {
          class: `banner limits-banner tone-${found.tone}`,
          'data-word': word,
          'data-testid': 'limits-banner',
          role: 'status',
        },
        h('span', { text: found.text }),
      ),
    );
  };
  const stop = data.subscribe(draw);
  return {
    update(next) {
      card = next;
      draw();
    },
    destroy() {
      stop();
      el.replaceChildren();
    },
  };
}

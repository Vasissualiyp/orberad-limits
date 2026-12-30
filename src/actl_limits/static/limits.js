// What the plugin adds to the web page: the Limits page, the banner of a chat and the status chips.
import { createData } from './data.js';

export function register(sdk) {
  const data = createData(sdk);
  const add = (point, item) => sdk.points.contribute(point, item);
  add('core.pages', {
    id: 'limits',
    title: 'Limits',
    icon: 'cpu',
    key: 'g l',
    route: '/app/x/limits',
    section: 'more',
    load: () => import('./page.js').then((module) => module.createPage(data, sdk)),
  });
  // mount answers at once; the module is loaded inside
  const later = (load) => (el, ctx) => {
    let view = null;
    let card;
    let gone = false;
    load().then(
      (make) => {
        if (gone) return;
        view = make(el, ctx);
        view.update(card);
      },
      () => {}, // the server went away meanwhile: the page works without the numbers
    );
    return {
      update(next) {
        card = next;
        view?.update(next);
      },
      destroy() {
        gone = true;
        view?.destroy();
      },
    };
  };
  add('core.chat_slots', {
    id: 'limits.banner',
    place: 'banner',
    order: 25,
    mount: later(() => import('./banner.js').then((m) => (el) => m.mountBanner(el, data))),
  });
  add('core.shell_slots', {
    id: 'limits.chips',
    place: 'status',
    mount: later(() => import('./chips.js').then((m) => (el, ctx) => m.mountChips(el, ctx, data))),
  });
}

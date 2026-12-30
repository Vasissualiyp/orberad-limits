// One shared poll of the numbers for everything that shows them: every 60 s while anything looks, and the
// countdowns tick every 30 s without asking again. Countdowns use the server's time.
import { keepLimits, tickGauges } from './gauge.js';

export const POLL_MS = 60000;
export const TICK_MS = 30000;

export function createData(sdk) {
  const listeners = new Set();
  let shown = null; // {limits, warn_at, stale_s, host}
  let offset = 0;
  let timers = [];
  let asking = false;

  const serverNow = () => Date.now() + offset;
  const tell = () => {
    for (const fn of listeners) fn(shown);
  };

  async function load() {
    if (asking) return;
    asking = true;
    try {
      const got = await sdk.api.get('/api/x/limits/snapshot');
      offset = got.now * 1000 - Date.now();
      shown = { ...got, limits: keepLimits(shown?.limits, got.limits, serverNow()) };
      tell();
    } catch {
      // the next pass asks again; what was shown stays, and says how old it is
    } finally {
      asking = false;
    }
  }

  function subscribe(fn) {
    listeners.add(fn);
    if (shown) fn(shown);
    if (listeners.size === 1) {
      load();
      const tick = () => {
        tickGauges(serverNow());
        tell();
      };
      timers = [setInterval(load, POLL_MS), setInterval(tick, TICK_MS)];
    }
    return () => {
      listeners.delete(fn);
      if (!listeners.size) for (const timer of timers) clearInterval(timer);
    };
  }

  return { subscribe, latest: () => shown, now: serverNow, load };
}

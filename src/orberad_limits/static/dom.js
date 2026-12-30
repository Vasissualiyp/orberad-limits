// The DOM helpers of the plugin's views. Text becomes text nodes; there is no way to pass markup through here.
export function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'text') el.textContent = String(v);
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? '' : String(v));
  }
  add(el, kids);
  return el;
}

function add(el, kids) {
  for (const kid of kids.flat(Infinity))
    if (kid != null && kid !== false && kid !== '')
      el.append(typeof kid === 'object' ? kid : String(kid));
}

export function clear(el, ...kids) {
  el.replaceChildren();
  add(el, kids);
  return el;
}

/** 15:05 today, Fri 09:05 within six days, else Jun 07 (as `orberad limits`). */
export function fmtWhen(epoch, nowMs) {
  const d = new Date(epoch * 1000),
    n = new Date(nowMs);
  if (Number.isNaN(d.getTime())) return '';
  const clock = d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
  if (d.toDateString() === n.toDateString()) return clock;
  if (Math.abs(d - n) < 6 * 86400000)
    return `${d.toLocaleDateString('en-GB', { weekday: 'short' })} ${clock}`;
  return d.toLocaleDateString('en-US', { month: 'short', day: '2-digit' });
}

/** '1h 01m', '59m' for seconds of work. */
export function fmtWorking(seconds) {
  const m = Math.floor((seconds || 0) / 60);
  return m >= 60 ? `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, '0')}m` : `${m}m`;
}

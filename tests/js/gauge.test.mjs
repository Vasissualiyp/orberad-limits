// The numbers behind a gauge (gauge.js), and what the cards and chips make of a passed window.
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { measure, settled } from '../../src/orberad_limits/static/cards.js';
import { chipText, warm } from '../../src/orberad_limits/static/chips.js';
import { fmtWhen, fmtWorking } from '../../src/orberad_limits/static/dom.js';
import {
  ageWord,
  arc,
  gaugeData,
  hmm,
  keepLimits,
  level,
} from '../../src/orberad_limits/static/gauge.js';

const S = 2_000_000_000; // now, in seconds
const NOW = S * 1000;
const w = (used_percentage, ahead = 5000) => ({ used_percentage, resets_at: S + ahead });
const snap = { warn_at: 90, stale_s: 1800 };

test('an arc is as long as what is used', () => {
  for (const [used, dash] of [
    [37, '37 63'],
    [8.256, '8.26 91.74'],
    ['64', '64 36'],
    [-3, '0 100'],
    [250, '100 0'],
    [undefined, '0 100'],
    [NaN, '0 100'],
  ])
    assert.equal(arc(used).dash, dash, String(used));
  assert.equal(arc(undefined).pct, null);
  assert.equal(arc(0).pct, 0);
});

test('the time in the centre', () => {
  const said = [1, 60, 61, 5000, 190_000, 0, -9, undefined, Infinity].map(hmm);
  assert.deepEqual(said, ['0:01', '0:01', '0:02', '1:24', '52:47', 'now', 'now', '–', '–']);
});

test('ages and working times', () => {
  assert.deepEqual([5, 1500, 8000, 500_000, -1].map(ageWord), ['1m', '25m', '2h', '5d', '']);
  assert.deepEqual([0, 3540, 3660, 90_000].map(fmtWorking), ['0m', '59m', '1h 01m', '25h 00m']);
});

test('when a window resets', () => {
  const at = new Date(2033, 4, 18, 9, 5).getTime();
  const after = (hours) => fmtWhen(at / 1000 + hours * 3600, at);
  assert.equal(after(6), '15:05');
  assert.equal(after(48), 'Fri 09:05');
  assert.equal(after(24 * 20), 'Jun 07');
  assert.equal(fmtWhen(1e300, at), '');
});

test('levels follow the setting', () => {
  assert.deepEqual(
    [undefined, 74.9, 75, 89.9, 90].map((p) => level(p)),
    'none ok warm warm hot'.split(' '),
  );
  assert.deepEqual(
    [74, 97, 98].map((p) => level(p, 98)),
    ['ok', 'warm', 'hot'],
  );
  assert.equal(level(60, 50), 'hot');
});

test('the rings: five hours outside; the week inside, or the month where there is no week', () => {
  const claude = gaugeData('claude', { ts: S, five_hour: w(6), seven_day: w(82) }, NOW);
  assert.deepEqual([claude.outer.pct, claude.inner.pct, claude.innerKey], [6, 82, 'seven_day']);
  assert.deepEqual(
    [claude.time, claude.level, claude.mark, claude.note],
    ['1:24', 'warm', '!', ''],
  );
  const codex = gaugeData('codex', { ts: S, month: w(37) }, NOW);
  assert.deepEqual([codex.outer.pct, codex.inner.dash, codex.innerKey], [null, '37 63', 'month']);
  assert.deepEqual([codex.stale, codex.note, codex.time], [false, '', '–']);
  const all = { ts: S, five_hour: w(1), seven_day: w(2), month: w(91) };
  assert.equal(gaugeData('opencode', all, NOW).inner.pct, 91);
});

test('why a gauge is dim', () => {
  const note = (d, opts) => gaugeData('claude', d, NOW, opts).note;
  assert.equal(note(null), 'no data');
  assert.equal(note({ error: 'timeout' }), 'unavailable');
  assert.equal(note({ ts: S, error: 'timeout', five_hour: w(5) }), 'stale');
  assert.equal(note({ ts: S, seven_day: w(5) }), 'no session data');
  assert.equal(note({ ts: S, five_hour: w(5, -1) }), 'reset due');
  assert.equal(note({ ts: S - 11_000, five_hour: w(5) }), 'stale 3h');
  assert.equal(note({ ts: S - 700, five_hour: w(5) }), '');
  assert.equal(note({ ts: S - 700, five_hour: w(5) }, { oldAfter: 600 }), 'stale 11m');
  assert.equal(note({ ts: S, kept: true, five_hour: w(5) }), 'stale');
});

test('a window whose reset has passed counts as unused everywhere', () => {
  const d = { ts: S, five_hour: w(97, -60), seven_day: w(12, 9000) };
  assert.deepEqual(settled(d, NOW).five_hour, w(0, -60));
  assert.equal(d.five_hour.used_percentage, 97, 'the numbers themselves stay');
  const g = measure('claude', d, NOW, snap);
  assert.deepEqual([g.outer.pct, g.level, g.mark, g.time], [0, 'ok', '', 'now']);
  assert.equal(chipText(d, NOW), '5h reset wk 12%');
  assert.equal(warm(d, NOW, 90), false);
});

test('a tool is warm by any of its windows and by the setting', () => {
  const d = { five_hour: w(1), seven_day: w(78), month: w(2) };
  assert.equal(warm(d, NOW, 90), true);
  assert.equal(warm({ five_hour: w(60) }, NOW, 90), false);
  assert.equal(warm({ five_hour: w(60) }, NOW, 55), true);
  assert.equal(warm({ error: 'network' }, NOW, 90), false);
});

test('an update that says less keeps the numbers', () => {
  const had = { codex: { ts: S - 90, five_hour: w(44), seven_day: w(21, 70_000) } };
  const after = (next, later = 0) => keepLimits(had, next, NOW + later).codex;
  for (const nothing of [undefined, {}, { codex: null }, { codex: { ts: S, error: 'timeout' } }]) {
    assert.deepEqual(after(nothing).five_hour, w(44));
    assert.equal(after(nothing).kept, true);
  }
  const week = { codex: { ts: S, seven_day: w(22, 70_000) } };
  assert.deepEqual([after(week).five_hour, after(week).seven_day], [w(44), w(22, 70_000)]);
  assert.equal(after(week, 5_000_001).five_hour, undefined, 'not past its reset');
  assert.equal(after({ codex: { ts: S, five_hour: w(45), seven_day: w(22) } }).kept, undefined);
  assert.deepEqual(keepLimits(undefined, 'nothing'), {});
});

test('odd numbers do not stop the page', () => {
  for (const resets_at of [Infinity, {}, undefined, '2033', -S, 1e18]) {
    const d = { five_hour: { used_percentage: 'much', resets_at }, month: { resets_at } };
    assert.equal(typeof gaugeData('opencode', d, NOW).time, 'string');
  }
});

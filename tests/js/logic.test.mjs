// The rules of the chat banner (logic.js).
import assert from 'node:assert/strict';
import { test } from 'node:test';
import { bannerFor, depleted, left, limitWarnings } from '../../src/orberad_limits/static/logic.js';

const S = 2_000_000_000;
const NOW = S * 1000;
const w = (used_percentage, ahead = 5000) => ({ used_percentage, resets_at: S + ahead });
const banner = (card, windows, warnAt) =>
  bannerFor({ state: 'idle', ...card }, { [card.kind]: windows }, NOW, warnAt);

test('how long until a reset', () => {
  const said = [0, 119, 3599, 3600, 40_000, 86_400, 700_000].map(left);
  assert.deepEqual(said, ['1m', '1m', '59m', '1h 00m', '11h 06m', '1d 0h', '8d 2h']);
});

test('which window is used up: the one that resets last, the short one from 99 %', () => {
  const of = (windows) => depleted('codex', { codex: windows }, NOW)?.window;
  assert.equal(of({ five_hour: w(98.9), seven_day: w(99.9), month: w(99.9) }), undefined);
  assert.equal(of({ five_hour: w(99) }), 'five_hour');
  assert.equal(of({ five_hour: w(100), seven_day: w(100, 200_000) }), 'seven_day');
  assert.equal(of({ five_hour: w(100, 0), month: w(120) }), 'month');
  assert.equal(depleted('codex', undefined, NOW), null);
});

test('the warnings of a tool', () => {
  const limits = { codex: { five_hour: w(74), seven_day: w(75.4, 90_000), error: 'timeout' } };
  assert.deepEqual(limitWarnings('codex', limits, NOW), [
    'codex is at 75% of its weekly window, resets in 1d 1h',
    'codex limits are unavailable: the numbers may be old',
  ]);
  assert.deepEqual(limitWarnings('claude', limits, NOW), []);
});

test('a tool that ran out', () => {
  assert.deepEqual(banner({ kind: 'codex' }, { month: w(100, 700_000) }), {
    kind: 'codex',
    tone: 'error',
    reset: NOW + 700_000_000,
    text: 'Codex is out of its monthly usage limit · resets in 8d 2h',
  });
  const limited = banner({ kind: 'opencode', state: 'limited' }, { five_hour: w(11) });
  assert.equal(limited.text, 'opencode is out of its usage limit');
});

test('a tool that is near its limit: the fullest window counts', () => {
  const windows = { five_hour: w(92), seven_day: w(96.7, 40_000) };
  const near = banner({ kind: 'claude' }, windows);
  assert.equal(near.text, 'Claude Code is at 97% of its weekly window · resets in 11h 06m');
  assert.equal(near.tone, 'warn');
  assert.equal(banner({ kind: 'claude' }, windows, 97), null);
  assert.equal(banner({ kind: 'claude' }, { five_hour: w(61) }, 60).tone, 'warn');
});

test('where there is no banner', () => {
  assert.equal(banner({ kind: 'codex' }, { month: w(0, 700_000) }), null, 'nothing used');
  assert.equal(banner({ kind: 'codex' }, { five_hour: w(100, -1) }), null, 'it has reset');
  assert.equal(banner({ kind: 'codex', sub: true }, { five_hour: w(100) }), null);
  assert.equal(banner({ kind: 'constructor', state: 'limited' }, {}), null);
  assert.equal(bannerFor(undefined, {}, NOW), null);
});

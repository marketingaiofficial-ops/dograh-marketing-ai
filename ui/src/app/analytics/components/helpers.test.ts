import { expect, it } from 'vitest';

import { presetRange, todayIn } from './Filters';
import { delta, fmtBucket, fmtDuration, fmtMs } from './format';

const now = new Date('2026-12-17T20:00:00Z'); // 18 Dec 01:30 in India

it('builds ranges in the workspace timezone', () => {
  expect(todayIn('Asia/Kolkata', now)).toBe('2026-12-18');
  expect(todayIn('UTC', now)).toBe('2026-12-17');
  expect(presetRange('7d', 'Asia/Kolkata', now)).toEqual({ start: '2026-12-12', end: '2026-12-18' });
  expect(presetRange('yesterday', 'UTC', now)).toEqual({ start: '2026-12-16', end: '2026-12-16' });
  expect(presetRange('mtd', 'UTC', now)).toEqual({ start: '2026-12-01', end: '2026-12-17' });
  expect(presetRange('lastmonth', 'UTC', now)).toEqual({ start: '2026-11-01', end: '2026-11-30' });
  expect(presetRange('lastmonth', 'UTC', new Date('2027-01-05T00:00:00Z'))).toEqual({
    start: '2026-12-01',
    end: '2026-12-31',
  });
  expect(presetRange('custom', 'UTC', now)).toBeNull();
});

it('formats deltas as points for rates and percent for counts', () => {
  expect(delta(55, 50, true)).toEqual({ text: '+5.0 pts', sign: 1 });
  expect(delta(10, 20, false)).toEqual({ text: '-50%', sign: -1 });
  expect(delta(3, 0, false)).toEqual({ text: 'new', sign: 1 });
  expect(delta(null, 5, false)).toBeNull();
});

it('formats durations, latency and bucket labels', () => {
  expect(fmtDuration(45)).toBe('45s');
  expect(fmtDuration(125)).toBe('2m 5s');
  expect(fmtMs(850)).toBe('850 ms');
  expect(fmtMs(1234)).toBe('1.23 s');
  expect(fmtBucket('2026-12-01T00:00:00+05:30', 'day')).toBe('1 Dec');
  expect(fmtBucket('2026-12-01T14:00:00+05:30', 'hour')).toBe('14:00');
  expect(fmtBucket('2026-12-01T00:00:00+05:30', 'month')).toBe('Dec 2026');
});

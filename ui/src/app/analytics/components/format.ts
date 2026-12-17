export function fmtNumber(value: number | null | undefined, digits = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '–';
  return value.toLocaleString('en-IN', {
    maximumFractionDigits: digits,
    minimumFractionDigits: 0,
  });
}

export function fmtPct(value: number | null | undefined): string {
  return value === null || value === undefined ? '–' : `${fmtNumber(value, 1)}%`;
}

export function fmtMs(value: number | null | undefined): string {
  if (value === null || value === undefined) return '–';
  return value >= 1000 ? `${(value / 1000).toFixed(2)} s` : `${Math.round(value)} ms`;
}

export function fmtDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return '–';
  const s = Math.round(seconds);
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  const rest = s % 60;
  if (m < 60) return rest ? `${m}m ${rest}s` : `${m}m`;
  const h = Math.floor(m / 60);
  return `${h}h ${m % 60}m`;
}

/** Label for a time bucket in the report's own timezone. */
export function fmtBucket(iso: string, bucket: 'hour' | 'day' | 'week' | 'month', short = true): string {
  // The server sends local wall time with its offset (e.g. 2026-12-01T00:00:00+05:30);
  // read the wall-clock fields directly so the label doesn't shift to the browser zone.
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2})/.exec(iso);
  if (!m) return iso;
  const [, y, mo, d, h] = m;
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const monthName = months[Number(mo) - 1];
  if (bucket === 'hour') return short ? `${h}:00` : `${Number(d)} ${monthName}, ${h}:00`;
  if (bucket === 'month') return `${monthName} ${y}`;
  if (bucket === 'week') return `${short ? '' : 'Week of '}${Number(d)} ${monthName}`;
  return `${Number(d)} ${monthName}`;
}

export type Direction = 'up-good' | 'down-good' | 'neutral';

/** Change vs the previous period: percentage points for rates, % for counts. */
export function delta(
  current: number | null | undefined,
  previous: number | null | undefined,
  isRate: boolean,
): { text: string; sign: -1 | 0 | 1 } | null {
  if (current === null || current === undefined || previous === null || previous === undefined) return null;
  if (isRate) {
    const diff = current - previous;
    const sign = diff > 0.05 ? 1 : diff < -0.05 ? -1 : 0;
    return { text: `${diff > 0 ? '+' : ''}${diff.toFixed(1)} pts`, sign };
  }
  if (previous === 0) {
    if (current === 0) return { text: '0%', sign: 0 };
    return { text: 'new', sign: 1 };
  }
  const pct = ((current - previous) / previous) * 100;
  const sign = pct > 0.5 ? 1 : pct < -0.5 ? -1 : 0;
  return { text: `${pct > 0 ? '+' : ''}${pct.toFixed(0)}%`, sign };
}

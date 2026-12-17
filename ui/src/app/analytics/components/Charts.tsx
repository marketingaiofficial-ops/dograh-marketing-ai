'use client';

import type { TooltipContentProps } from 'recharts';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { NameType, ValueType } from 'recharts/types/component/DefaultTooltipContent';

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import type { SeriesPoint, Slice } from '@/lib/analyticsApi';

import { fmtBucket, fmtDuration, fmtMs, fmtNumber, fmtPct } from './format';
import { AXIS_TICK, SERIES } from './vizTheme';

type Bucket = 'hour' | 'day' | 'week' | 'month';

export function ChartCard({
  title,
  description,
  children,
  className,
}: {
  title: string;
  description?: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <Card className={className}>
      <CardHeader className="pb-2">
        <CardTitle className="text-base">{title}</CardTitle>
        {description && <CardDescription>{description}</CardDescription>}
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  );
}

function TooltipBox({
  title,
  rows,
}: {
  title: string;
  rows: { label: string; value: string; color?: string }[];
}) {
  return (
    <div className="rounded-md border bg-popover px-3 py-2 text-xs shadow-md">
      <p className="mb-1 font-medium text-foreground">{title}</p>
      {rows.map((r) => (
        <p key={r.label} className="flex items-center gap-2 text-muted-foreground">
          {r.color && <span className="inline-block h-2 w-2 rounded-full" style={{ background: r.color }} />}
          <span>{r.label}</span>
          <span className="ml-auto pl-3 font-medium tabular-nums text-foreground">{r.value}</span>
        </p>
      ))}
    </div>
  );
}

const legendStyle = { fontSize: 12, color: 'var(--viz-ink-2)' };

type TooltipProps = TooltipContentProps<ValueType, NameType>;

function point(payload: TooltipProps['payload']): SeriesPoint | null {
  return (payload?.[0]?.payload as SeriesPoint | undefined) ?? null;
}

export function CallsOverTime({ data, bucket }: { data: SeriesPoint[]; bucket: Bucket }) {
  const tip = ({ active, payload, label }: TooltipProps) => {
    const p = point(payload);
    if (!active || !p || label === undefined) return null;
    return (
      <TooltipBox
        title={fmtBucket(String(label), bucket, false)}
        rows={[
          { label: 'Successful', value: fmtNumber(p.successful), color: SERIES[0] },
          { label: 'Not successful', value: fmtNumber(p.unsuccessful), color: SERIES[1] },
          { label: 'Total calls', value: fmtNumber(p.calls) },
          { label: 'Success rate', value: fmtPct(p.success_rate) },
        ]}
      />
    );
  };
  return (
    <ResponsiveContainer width="100%" height={260}>
      <BarChart data={data} margin={{ top: 8, right: 8, left: -12, bottom: 0 }} barCategoryGap="20%">
        <CartesianGrid vertical={false} stroke="var(--viz-grid)" />
        <XAxis
          dataKey="bucket_start"
          tickFormatter={(v) => fmtBucket(v, bucket)}
          tick={AXIS_TICK}
          axisLine={{ stroke: 'var(--viz-axis)' }}
          tickLine={false}
          minTickGap={16}
        />
        <YAxis allowDecimals={false} tick={AXIS_TICK} axisLine={false} tickLine={false} width={40} />
        <Tooltip content={tip} cursor={{ fill: 'var(--viz-track)' }} />
        <Legend wrapperStyle={legendStyle} iconType="circle" iconSize={8} />
        <Bar dataKey="successful" name="Successful" stackId="c" fill={SERIES[0]} stroke="var(--card)" strokeWidth={1} />
        <Bar
          dataKey="unsuccessful"
          name="Not successful"
          stackId="c"
          fill={SERIES[1]}
          stroke="var(--card)"
          strokeWidth={1}
          radius={[4, 4, 0, 0]}
        />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function MinutesOverTime({ data, bucket }: { data: SeriesPoint[]; bucket: Bucket }) {
  const tip = ({ active, payload, label }: TooltipProps) => {
    const p = point(payload);
    if (!active || !p || label === undefined) return null;
    return (
      <TooltipBox
        title={fmtBucket(String(label), bucket, false)}
        rows={[
          { label: 'Minutes', value: fmtNumber(p.minutes, 1) },
          { label: 'Avg duration', value: fmtDuration(p.avg_duration_seconds) },
        ]}
      />
    );
  };
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart data={data} margin={{ top: 8, right: 8, left: -12, bottom: 0 }} barCategoryGap="20%">
        <CartesianGrid vertical={false} stroke="var(--viz-grid)" />
        <XAxis
          dataKey="bucket_start"
          tickFormatter={(v) => fmtBucket(v, bucket)}
          tick={AXIS_TICK}
          axisLine={{ stroke: 'var(--viz-axis)' }}
          tickLine={false}
          minTickGap={16}
        />
        <YAxis tick={AXIS_TICK} axisLine={false} tickLine={false} width={40} />
        <Tooltip content={tip} cursor={{ fill: 'var(--viz-track)' }} />
        <Bar dataKey="minutes" name="Minutes" fill={SERIES[0]} radius={[4, 4, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function LatencyOverTime({ data, bucket }: { data: SeriesPoint[]; bucket: Bucket }) {
  const tip = ({ active, payload, label }: TooltipProps) => {
    const p = point(payload);
    if (!active || !p || label === undefined) return null;
    return (
      <TooltipBox
        title={fmtBucket(String(label), bucket, false)}
        rows={[
          { label: 'Median (p50)', value: fmtMs(p.latency_p50_ms), color: SERIES[0] },
          { label: 'Slowest 10% (p90)', value: fmtMs(p.latency_p90_ms), color: SERIES[1] },
        ]}
      />
    );
  };
  return (
    <ResponsiveContainer width="100%" height={220}>
      <LineChart data={data} margin={{ top: 8, right: 8, left: -4, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke="var(--viz-grid)" />
        <XAxis
          dataKey="bucket_start"
          tickFormatter={(v) => fmtBucket(v, bucket)}
          tick={AXIS_TICK}
          axisLine={{ stroke: 'var(--viz-axis)' }}
          tickLine={false}
          minTickGap={16}
        />
        <YAxis
          tick={AXIS_TICK}
          axisLine={false}
          tickLine={false}
          width={48}
          tickFormatter={(v) => `${(v / 1000).toFixed(1)}s`}
        />
        <Tooltip content={tip} cursor={{ stroke: 'var(--viz-axis)' }} />
        <Legend wrapperStyle={legendStyle} iconType="circle" iconSize={8} />
        <Line
          type="monotone"
          dataKey="latency_p50_ms"
          name="Median (p50)"
          stroke={SERIES[0]}
          strokeWidth={2}
          dot={false}
          activeDot={{ r: 4, stroke: 'var(--card)', strokeWidth: 2 }}
          connectNulls
        />
        <Line
          type="monotone"
          dataKey="latency_p90_ms"
          name="Slowest 10% (p90)"
          stroke={SERIES[1]}
          strokeWidth={2}
          dot={false}
          activeDot={{ r: 4, stroke: 'var(--card)', strokeWidth: 2 }}
          connectNulls
        />
      </LineChart>
    </ResponsiveContainer>
  );
}

export function SuccessRateOverTime({ data, bucket }: { data: SeriesPoint[]; bucket: Bucket }) {
  const tip = ({ active, payload, label }: TooltipProps) => {
    const p = point(payload);
    if (!active || !p || label === undefined) return null;
    return (
      <TooltipBox
        title={fmtBucket(String(label), bucket, false)}
        rows={[
          { label: 'Success rate', value: fmtPct(p.success_rate) },
          { label: 'Calls', value: fmtNumber(p.calls) },
        ]}
      />
    );
  };
  return (
    <ResponsiveContainer width="100%" height={220}>
      <LineChart data={data} margin={{ top: 8, right: 8, left: -4, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke="var(--viz-grid)" />
        <XAxis
          dataKey="bucket_start"
          tickFormatter={(v) => fmtBucket(v, bucket)}
          tick={AXIS_TICK}
          axisLine={{ stroke: 'var(--viz-axis)' }}
          tickLine={false}
          minTickGap={16}
        />
        <YAxis
          domain={[0, 100]}
          ticks={[0, 25, 50, 75, 100]}
          tick={AXIS_TICK}
          axisLine={false}
          tickLine={false}
          width={48}
          tickFormatter={(v) => `${v}%`}
        />
        <Tooltip content={tip} cursor={{ stroke: 'var(--viz-axis)' }} />
        <Line
          type="monotone"
          dataKey="success_rate"
          name="Success rate"
          stroke={SERIES[0]}
          strokeWidth={2}
          dot={false}
          activeDot={{ r: 4, stroke: 'var(--card)', strokeWidth: 2 }}
          connectNulls
        />
      </LineChart>
    </ResponsiveContainer>
  );
}

/** Ranked horizontal bars in plain HTML: one hue, labels and values in text ink. */
export function BarList({
  items,
  empty = 'No data in this range',
  color = SERIES[0],
  colorFor,
  limit = 8,
}: {
  items: Slice[];
  empty?: string;
  color?: string;
  colorFor?: (key: string) => string;
  limit?: number;
}) {
  const shown = items.slice(0, limit);
  const max = Math.max(1, ...shown.map((i) => i.count));
  if (!shown.length) return <p className="py-6 text-center text-sm text-muted-foreground">{empty}</p>;
  return (
    <ul className="space-y-2.5">
      {shown.map((item) => (
        <li key={item.key} title={`${item.label}: ${item.count} (${item.percentage}%)`}>
          <div className="mb-1 flex items-baseline justify-between gap-3 text-sm">
            <span className="truncate text-foreground">{item.label}</span>
            <span className="shrink-0 tabular-nums text-muted-foreground">
              {fmtNumber(item.count)} <span className="text-xs">· {fmtPct(item.percentage)}</span>
            </span>
          </div>
          <div className="h-2 w-full rounded-full" style={{ background: 'var(--viz-track)' }}>
            <div
              className="h-2 rounded-full"
              style={{
                width: `${Math.max(2, (item.count / max) * 100)}%`,
                background: colorFor ? colorFor(item.key) : color,
              }}
            />
          </div>
        </li>
      ))}
      {items.length > limit && (
        <li className="text-xs text-muted-foreground">+ {items.length - limit} more</li>
      )}
    </ul>
  );
}

export function DurationHistogram({ items }: { items: Slice[] }) {
  const tip = ({ active, payload }: TooltipProps) => {
    const p = payload?.[0]?.payload as Slice | undefined;
    if (!active || !p) return null;
    return <TooltipBox title={p.label} rows={[{ label: 'Calls', value: `${fmtNumber(p.count)} (${fmtPct(p.percentage)})` }]} />;
  };
  return (
    <ResponsiveContainer width="100%" height={200}>
      <BarChart data={items} margin={{ top: 8, right: 8, left: -12, bottom: 0 }} barCategoryGap="15%">
        <CartesianGrid vertical={false} stroke="var(--viz-grid)" />
        <XAxis dataKey="label" tick={AXIS_TICK} axisLine={{ stroke: 'var(--viz-axis)' }} tickLine={false} />
        <YAxis allowDecimals={false} tick={AXIS_TICK} axisLine={false} tickLine={false} width={40} />
        <Tooltip content={tip} cursor={{ fill: 'var(--viz-track)' }} />
        <Bar dataKey="count" name="Calls" fill={SERIES[0]} radius={[4, 4, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  );
}

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

/** Weekday x hour grid, one-hue sequential ramp (lightest = no calls). */
export function BusyHoursHeatmap({ cells }: { cells: { weekday: number; hour: number; count: number }[] }) {
  const max = Math.max(0, ...cells.map((c) => c.count));
  const step = (count: number) => {
    if (count === 0 || max === 0) return 'var(--viz-seq-0)';
    const level = Math.min(7, Math.max(1, Math.ceil((count / max) * 7)));
    return `var(--viz-seq-${level})`;
  };
  const byKey = new Map(cells.map((c) => [`${c.weekday}-${c.hour}`, c.count]));
  return (
    <div className="overflow-x-auto">
      <div className="inline-grid min-w-full gap-[2px]" style={{ gridTemplateColumns: `36px repeat(24, minmax(14px, 1fr))` }}>
        <div />
        {Array.from({ length: 24 }, (_, h) => (
          <div key={`h${h}`} className="text-center text-[10px] tabular-nums text-muted-foreground">
            {h % 3 === 0 ? h : ''}
          </div>
        ))}
        {DAYS.map((day, d) => (
          <div key={day} className="contents">
            <div className="pr-1 text-right text-[11px] leading-[18px] text-muted-foreground">{day}</div>
            {Array.from({ length: 24 }, (_, h) => {
              const count = byKey.get(`${d}-${h}`) ?? 0;
              return (
                <div
                  key={`${d}-${h}`}
                  className="h-[18px] rounded-[3px]"
                  style={{ background: step(count) }}
                  title={`${day} ${String(h).padStart(2, '0')}:00 – ${count} call${count === 1 ? '' : 's'}`}
                />
              );
            })}
          </div>
        ))}
      </div>
      <div className="mt-3 flex items-center justify-end gap-1.5 text-[11px] text-muted-foreground">
        <span>Fewer</span>
        {[0, 1, 3, 5, 7].map((l) => (
          <span key={l} className="inline-block h-3 w-3 rounded-[3px]" style={{ background: `var(--viz-seq-${l})` }} />
        ))}
        <span>More</span>
      </div>
    </div>
  );
}

'use client';

import { ArrowDownRight, ArrowUpRight, Minus } from 'lucide-react';

import { Card, CardContent } from '@/components/ui/card';
import type { Kpis } from '@/lib/analyticsApi';

import { delta, type Direction, fmtDuration, fmtMs, fmtNumber, fmtPct } from './format';

interface TileSpec {
  label: string;
  value: string;
  sub?: string;
  current: number | null | undefined;
  previous: number | null | undefined;
  isRate?: boolean;
  direction: Direction;
  hint?: string;
}

function Delta({ spec }: { spec: TileSpec }) {
  const d = delta(spec.current, spec.previous, !!spec.isRate);
  if (!d) return null;
  const Icon = d.sign > 0 ? ArrowUpRight : d.sign < 0 ? ArrowDownRight : Minus;
  let tone = 'text-muted-foreground';
  if (spec.direction !== 'neutral' && d.sign !== 0) {
    const good = (spec.direction === 'up-good') === d.sign > 0;
    tone = good ? 'text-[color:var(--viz-good)]' : 'text-[color:var(--viz-bad)]';
  }
  return (
    <span className={`inline-flex items-center gap-0.5 text-xs font-medium ${tone}`} title="Compared with the previous period of the same length">
      <Icon className="h-3.5 w-3.5" aria-hidden />
      {d.text}
    </span>
  );
}

function Tile({ spec }: { spec: TileSpec }) {
  return (
    <Card className="py-0" title={spec.hint}>
      <CardContent className="p-4">
        <p className="text-xs font-medium text-muted-foreground">{spec.label}</p>
        <p className="mt-1 text-2xl font-semibold tracking-tight">{spec.value}</p>
        <div className="mt-1 flex min-h-[18px] flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
          <Delta spec={spec} />
          {spec.sub && <span>{spec.sub}</span>}
        </div>
      </CardContent>
    </Card>
  );
}

export function KpiTiles({
  kpis,
  previous,
  scope,
  contentHidden,
}: {
  kpis: Kpis;
  previous: Kpis | null;
  scope: 'calls' | 'chats';
  contentHidden: boolean;
}) {
  const p = previous;
  const noun = scope === 'chats' ? 'chats' : 'calls';
  const tiles: TileSpec[] = [
    {
      label: `Total ${noun}`,
      value: fmtNumber(kpis.total_calls),
      current: kpis.total_calls,
      previous: p?.total_calls,
      direction: 'neutral',
    },
    {
      label: 'Success rate',
      value: fmtPct(kpis.success_rate),
      sub: `${fmtNumber(kpis.successful_calls)} successful`,
      current: kpis.success_rate,
      previous: p?.success_rate,
      isRate: true,
      direction: 'up-good',
    },
    {
      label: scope === 'chats' ? 'Answered rate' : 'Connected rate',
      value: fmtPct(kpis.connect_rate),
      sub: `${fmtNumber(kpis.connected_calls)} connected`,
      current: kpis.connect_rate,
      previous: p?.connect_rate,
      isRate: true,
      direction: 'up-good',
    },
    {
      label: 'Minutes',
      value: fmtNumber(kpis.total_minutes, 1),
      current: kpis.total_minutes,
      previous: p?.total_minutes,
      direction: 'neutral',
    },
    {
      label: 'Avg duration',
      value: fmtDuration(kpis.avg_duration_seconds),
      sub: kpis.median_duration_seconds !== null ? `median ${fmtDuration(kpis.median_duration_seconds)}` : undefined,
      current: kpis.avg_duration_seconds,
      previous: p?.avg_duration_seconds,
      direction: 'neutral',
    },
    {
      label: 'Response latency',
      value: fmtMs(kpis.latency_p50_ms),
      sub: kpis.latency_p90_ms !== null ? `p90 ${fmtMs(kpis.latency_p90_ms)}` : undefined,
      current: kpis.latency_p50_ms,
      previous: p?.latency_p50_ms,
      direction: 'down-good',
      hint: 'Median time from the caller finishing to the agent starting to speak',
    },
    {
      label: 'Transfers',
      value: fmtNumber(kpis.transfers),
      sub: fmtPct(kpis.transfer_rate),
      current: kpis.transfers,
      previous: p?.transfers,
      direction: 'neutral',
    },
    {
      label: 'Peak concurrent',
      value: fmtNumber(kpis.peak_concurrency),
      current: kpis.peak_concurrency,
      previous: p?.peak_concurrency,
      direction: 'neutral',
      hint: 'Most calls running at the same time in this range',
    },
    {
      label: 'Voicemail',
      value: fmtNumber(kpis.voicemails),
      sub: fmtPct(kpis.voicemail_rate),
      current: kpis.voicemail_rate,
      previous: p?.voicemail_rate,
      isRate: true,
      direction: 'down-good',
    },
    {
      label: 'Errors',
      value: fmtNumber(kpis.errors),
      sub: fmtPct(kpis.error_rate),
      current: kpis.error_rate,
      previous: p?.error_rate,
      isRate: true,
      direction: 'down-good',
    },
  ];
  if (!contentHidden) {
    tiles.push(
      {
        label: 'Avg QA score',
        value: kpis.avg_qa_score !== null ? `${fmtNumber(kpis.avg_qa_score, 1)}/10` : '–',
        sub: kpis.qa_scored_calls ? `${fmtNumber(kpis.qa_scored_calls)} scored` : 'Add a QA node to score calls',
        current: kpis.avg_qa_score,
        previous: p?.avg_qa_score,
        direction: 'up-good',
      },
      {
        label: 'Negative sentiment',
        value: fmtPct(kpis.negative_sentiment_rate),
        sub: kpis.sentiment_rated_calls ? `of ${fmtNumber(kpis.sentiment_rated_calls)} rated` : undefined,
        current: kpis.negative_sentiment_rate,
        previous: p?.negative_sentiment_rate,
        isRate: true,
        direction: 'down-good',
      },
    );
  }
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
      {tiles.map((t) => (
        <Tile key={t.label} spec={t} />
      ))}
    </div>
  );
}

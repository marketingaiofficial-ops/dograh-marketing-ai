'use client';

import { useMemo, useState } from 'react';

import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import type { AgentRow, AnalyticsReport, FieldSummary } from '@/lib/analyticsApi';

import { BarList } from './Charts';
import { fmtDuration, fmtMs, fmtNumber, fmtPct } from './format';
import { SERIES } from './vizTheme';

const num = 'text-right tabular-nums';

type SortKey = 'calls' | 'success_rate' | 'minutes' | 'latency_p50_ms' | 'errors';

export function AgentsTable({ agents, showQa, onPick }: { agents: AgentRow[]; showQa: boolean; onPick?: (id: number) => void }) {
  const [sort, setSort] = useState<SortKey>('calls');
  const rows = useMemo(
    () =>
      [...agents].sort((a, b) => {
        const av = a[sort] ?? -1;
        const bv = b[sort] ?? -1;
        return (bv as number) - (av as number);
      }),
    [agents, sort],
  );
  if (!agents.length) return <p className="py-6 text-center text-sm text-muted-foreground">No calls in this range</p>;
  const head = (key: SortKey, label: string) => (
    <TableHead className="text-right">
      <button
        type="button"
        className={`hover:text-foreground ${sort === key ? 'font-semibold text-foreground' : ''}`}
        onClick={() => setSort(key)}
      >
        {label}
      </button>
    </TableHead>
  );
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Agent</TableHead>
          {head('calls', 'Calls')}
          {head('success_rate', 'Success')}
          <TableHead className="text-right">Connected</TableHead>
          {head('minutes', 'Minutes')}
          <TableHead className="text-right">Avg duration</TableHead>
          {head('latency_p50_ms', 'Latency p50')}
          <TableHead className="text-right">Transfers</TableHead>
          {head('errors', 'Errors')}
          {showQa && <TableHead className="text-right">QA</TableHead>}
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((a) => (
          <TableRow key={a.workflow_id}>
            <TableCell className="max-w-[220px] truncate font-medium">
              {onPick ? (
                <button type="button" className="truncate text-left hover:underline" onClick={() => onPick(a.workflow_id)} title="Show only this agent">
                  {a.name}
                </button>
              ) : (
                a.name
              )}
            </TableCell>
            <TableCell className={num}>{fmtNumber(a.calls)}</TableCell>
            <TableCell className={num}>{fmtPct(a.success_rate)}</TableCell>
            <TableCell className={num}>{fmtNumber(a.connected)}</TableCell>
            <TableCell className={num}>{fmtNumber(a.minutes, 1)}</TableCell>
            <TableCell className={num}>{fmtDuration(a.avg_duration_seconds)}</TableCell>
            <TableCell className={num}>{fmtMs(a.latency_p50_ms)}</TableCell>
            <TableCell className={num}>{fmtNumber(a.transfers)}</TableCell>
            <TableCell className={num}>{fmtNumber(a.errors)}</TableCell>
            {showQa && <TableCell className={num}>{a.avg_qa_score !== null ? a.avg_qa_score.toFixed(1) : '–'}</TableCell>}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

export function LatencyBreakdown({ latency }: { latency: AnalyticsReport['latency'] }) {
  const rows = [
    { key: 'end_to_end', label: 'End to end (caller stops → agent speaks)', stats: latency.end_to_end },
    { key: 'stt', label: 'Speech to text (first result)', stats: latency.stt },
    { key: 'llm', label: 'LLM (first token)', stats: latency.llm },
    { key: 'tts', label: 'Text to speech (first audio)', stats: latency.tts },
  ];
  const max = Math.max(1, ...rows.map((r) => r.stats.p90_ms ?? 0));
  if (!rows.some((r) => r.stats.samples)) {
    return <p className="py-6 text-center text-sm text-muted-foreground">No latency measurements in this range</p>;
  }
  return (
    <div className="space-y-3">
      {rows.map((r) => (
        <div key={r.key} title={`${r.stats.samples} measurements`}>
          <div className="mb-1 flex items-baseline justify-between gap-3 text-sm">
            <span className="text-foreground">{r.label}</span>
            <span className="shrink-0 tabular-nums text-muted-foreground">
              p50 <span className="font-medium text-foreground">{fmtMs(r.stats.p50_ms)}</span> · p90 {fmtMs(r.stats.p90_ms)}
            </span>
          </div>
          <div className="relative h-2 w-full rounded-full" style={{ background: 'var(--viz-track)' }}>
            <div
              className="absolute left-0 top-0 h-2 rounded-full opacity-35"
              style={{ width: `${((r.stats.p90_ms ?? 0) / max) * 100}%`, background: SERIES[0] }}
            />
            <div
              className="absolute left-0 top-0 h-2 rounded-full"
              style={{ width: `${((r.stats.p50_ms ?? 0) / max) * 100}%`, background: SERIES[0] }}
            />
          </div>
        </div>
      ))}
      <p className="text-xs text-muted-foreground">Solid bar: median (p50). Light bar: slowest 10% (p90).</p>
    </div>
  );
}

export function NodesTable({ nodes }: { nodes: AnalyticsReport['nodes'] }) {
  if (!nodes.length) return <p className="py-6 text-center text-sm text-muted-foreground">No flow steps recorded in this range</p>;
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Step</TableHead>
          <TableHead className="text-right">Reached</TableHead>
          <TableHead className="text-right">Ended here</TableHead>
          <TableHead className="text-right">Caller hung up here</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {nodes.map((n) => (
          <TableRow key={n.node}>
            <TableCell className="max-w-[240px] truncate font-medium">{n.node}</TableCell>
            <TableCell className={num}>{fmtNumber(n.reached)}</TableCell>
            <TableCell className={num}>{fmtNumber(n.ended_here)}</TableCell>
            <TableCell className={num}>
              {fmtNumber(n.hangups_here)} <span className="text-xs text-muted-foreground">({fmtPct(n.hangup_rate)})</span>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

export function ToolsTable({ tools }: { tools: AnalyticsReport['tools'] }) {
  if (!tools.length) return <p className="py-6 text-center text-sm text-muted-foreground">No tool calls in this range</p>;
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Tool</TableHead>
          <TableHead className="text-right">Calls</TableHead>
          <TableHead className="text-right">Looks failed</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {tools.map((t) => (
          <TableRow key={t.name}>
            <TableCell className="max-w-[240px] truncate font-medium">{t.name}</TableCell>
            <TableCell className={num}>{fmtNumber(t.calls)}</TableCell>
            <TableCell className={num}>
              {fmtNumber(t.failures)} <span className="text-xs text-muted-foreground">({fmtPct(t.failure_rate)})</span>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

export function FieldsExplorer({ fields, total }: { fields: FieldSummary[]; total: number }) {
  const [name, setName] = useState<string>('');
  const field = fields.find((f) => f.name === name) ?? fields[0];
  if (!field) {
    return (
      <p className="py-6 text-center text-sm text-muted-foreground">
        No extracted fields yet. Add variables to extract in an agent&apos;s nodes (for example appointment_booked or
        interest_level) and they will show up here.
      </p>
    );
  }
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <Select value={field.name} onValueChange={setName}>
          <SelectTrigger className="w-[240px]" aria-label="Extracted field">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {fields.map((f) => (
              <SelectItem key={f.name} value={f.name}>
                {f.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <span className="text-sm text-muted-foreground">
          Filled on {fmtNumber(field.filled)} of {fmtNumber(total)} calls ({fmtPct(field.fill_rate)}) ·{' '}
          {fmtNumber(field.distinct_values)} different values
        </span>
      </div>
      {field.number_stats && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {(['avg', 'min', 'max', 'sum'] as const).map((k) => (
            <div key={k} className="rounded-md border px-3 py-2">
              <p className="text-xs uppercase text-muted-foreground">{k}</p>
              <p className="text-lg font-semibold tabular-nums">{fmtNumber(field.number_stats![k], 2)}</p>
            </div>
          ))}
        </div>
      )}
      <BarList
        items={field.top_values.map((v) => ({
          key: v.value,
          label: v.value,
          count: v.count,
          percentage: field.filled ? Math.round((v.count / field.filled) * 1000) / 10 : 0,
        }))}
      />
    </div>
  );
}

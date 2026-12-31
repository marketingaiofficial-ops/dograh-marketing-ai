'use client';

import { Download, FileText, RefreshCw } from 'lucide-react';
import Link from 'next/link';
import { useCallback, useEffect, useMemo, useState } from 'react';

import {
  getPreferencesApiV1OrganizationsPreferencesGet,
  getWorkflowOptionsApiV1OrganizationsReportsWorkflowsGet,
} from '@/client/sdk.gen';
import { PageLayout } from '@/components/layout/PageLayout';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { useAccess } from '@/context/AccessContext';
import { Perm } from '@/lib/access/permissions';
import {
  type AnalyticsQuery,
  type AnalyticsReport,
  downloadAnalyticsCsv,
  fetchAnalyticsReport,
} from '@/lib/analyticsApi';
import { useAuth } from '@/lib/auth';
import { getLocalTimezone } from '@/lib/dateTime';

import {
  BarList,
  BusyHoursHeatmap,
  CallsOverTime,
  ChartCard,
  DurationHistogram,
  LatencyOverTime,
  MinutesOverTime,
  SuccessRateOverTime,
} from './components/Charts';
import {
  DEFAULT_SUCCESS,
  presetRange,
  RANGE_LABELS,
  type RangePreset,
  SuccessRuleButton,
  type SuccessSettings,
} from './components/Filters';
import { KpiTiles } from './components/Kpis';
import { AgentsTable, FieldsExplorer, LatencyBreakdown, NodesTable, ToolsTable } from './components/Tables';
import { VIZ_STYLE } from './components/vizTheme';

const SUCCESS_KEY = 'yvos.analytics.success';

const SENTIMENT_COLOR: Record<string, string> = {
  positive: 'var(--viz-pos)',
  neutral: 'var(--viz-neutral)',
  negative: 'var(--viz-neg)',
  'not rated': 'var(--viz-track)',
};

function loadSuccess(): SuccessSettings {
  if (typeof window === 'undefined') return DEFAULT_SUCCESS;
  try {
    const raw = window.localStorage.getItem(SUCCESS_KEY);
    if (!raw) return DEFAULT_SUCCESS;
    const parsed = JSON.parse(raw) as Partial<SuccessSettings>;
    return {
      mode: parsed.mode === 'dispositions' || parsed.mode === 'field' ? parsed.mode : 'auto',
      values: Array.isArray(parsed.values) ? parsed.values.map(String) : [],
      field: typeof parsed.field === 'string' ? parsed.field : '',
      minSeconds: typeof parsed.minSeconds === 'number' ? parsed.minSeconds : 30,
    };
  } catch {
    return DEFAULT_SUCCESS;
  }
}

export default function AnalyticsPage() {
  const auth = useAuth();
  const { can } = useAccess();
  const ready = !auth.loading && auth.isAuthenticated;

  const [timezone, setTimezone] = useState<string | null>(null);
  const [preset, setPreset] = useState<RangePreset>('7d');
  const [custom, setCustom] = useState<{ start: string; end: string }>({ start: '', end: '' });
  const [scope, setScope] = useState<'calls' | 'chats'>('calls');
  const [workflowId, setWorkflowId] = useState<string>('all');
  const [callType, setCallType] = useState<'all' | 'inbound' | 'outbound'>('all');
  const [bucket, setBucket] = useState<'auto' | 'hour' | 'day' | 'week' | 'month'>('auto');
  const [compare, setCompare] = useState(true);
  const [success, setSuccess] = useState<SuccessSettings>(DEFAULT_SUCCESS);
  const [workflows, setWorkflows] = useState<{ id: number; name: string }[]>([]);
  const [report, setReport] = useState<AnalyticsReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => setSuccess(loadSuccess()), []);

  const updateSuccess = (value: SuccessSettings) => {
    setSuccess(value);
    try {
      window.localStorage.setItem(SUCCESS_KEY, JSON.stringify(value));
    } catch {
      /* private mode: keep it for this visit only */
    }
  };

  // Workspace timezone (falls back to the browser's).
  useEffect(() => {
    if (!ready) return;
    const controller = new AbortController();
    getPreferencesApiV1OrganizationsPreferencesGet({ signal: controller.signal })
      .then((r) => {
        if (!controller.signal.aborted) setTimezone(r.data?.timezone || getLocalTimezone());
      })
      .catch(() => {
        if (!controller.signal.aborted) setTimezone(getLocalTimezone());
      });
    return () => controller.abort();
  }, [ready]);

  // Agent list for the filter. Members who can't list agents still get the
  // names of agents that appear in the report.
  useEffect(() => {
    if (!ready) return;
    getWorkflowOptionsApiV1OrganizationsReportsWorkflowsGet({})
      .then((r) => {
        if (r.data) setWorkflows(r.data);
      })
      .catch(() => undefined);
  }, [ready]);

  const range = useMemo(() => {
    if (!timezone) return null;
    if (preset === 'custom') {
      if (!custom.start || !custom.end || custom.end < custom.start) return null;
      return custom;
    }
    return presetRange(preset, timezone);
  }, [preset, custom, timezone]);

  const query: AnalyticsQuery | null = useMemo(() => {
    if (!range || !timezone) return null;
    return {
      start: range.start,
      end: range.end,
      timezone,
      scope,
      workflowId: workflowId === 'all' ? undefined : Number(workflowId),
      callType: callType === 'all' ? undefined : callType,
      bucket: bucket === 'auto' ? undefined : bucket,
      compare,
      successMode: success.mode,
      successValues: success.values,
      successField: success.field,
      successMinSeconds: success.minSeconds,
    };
  }, [range, timezone, scope, workflowId, callType, bucket, compare, success]);

  useEffect(() => {
    if (!ready || !query) return;
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    fetchAnalyticsReport(query, controller.signal)
      .then((r) => {
        if (!controller.signal.aborted) setReport(r);
      })
      .catch((e: unknown) => {
        if (controller.signal.aborted) return;
        setError(e instanceof Error ? e.message : 'Could not load analytics');
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [ready, query, reloadKey]);

  const agentOptions = useMemo(() => {
    const map = new Map<number, string>(workflows.map((w) => [w.id, w.name]));
    report?.agents.forEach((a) => {
      if (!map.has(a.workflow_id)) map.set(a.workflow_id, a.name);
    });
    return Array.from(map, ([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name));
  }, [workflows, report]);

  const onExport = useCallback(async () => {
    if (!query) return;
    setExporting(true);
    try {
      await downloadAnalyticsCsv(query);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not export calls');
    } finally {
      setExporting(false);
    }
  }, [query]);

  const canExport = can(Perm.CALLS_CONTENT_READ);
  const contentHidden = report?.content_hidden ?? false;
  const noun = scope === 'chats' ? 'chats' : 'calls';
  const bucketKind = report?.range.bucket ?? 'day';
  const empty = report && report.kpis.total_calls === 0;

  return (
    <PageLayout
      eyebrow="manage"
      title="Analytics"
      description="How your agents perform: volume, success, latency, outcomes and where callers drop off."
      actions={
        <>
          <Button variant="ghost" size="sm" asChild>
            <Link href="/reports">
              <FileText className="mr-1.5 h-4 w-4" />
              Daily report
            </Link>
          </Button>
          {canExport && (
            <Button variant="outline" size="sm" onClick={onExport} disabled={!query || exporting}>
              <Download className="mr-1.5 h-4 w-4" />
              {exporting ? 'Exporting…' : 'Export CSV'}
            </Button>
          )}
        </>
      }
    >
      <style>{VIZ_STYLE}</style>
      <div className="viz-root space-y-6">
        {/* Filters: one row above every chart. */}
        <div className="flex flex-wrap items-center gap-2">
          <Tabs value={scope} onValueChange={(v) => setScope(v as 'calls' | 'chats')}>
            <TabsList>
              <TabsTrigger value="calls">Calls</TabsTrigger>
              <TabsTrigger value="chats">Chats</TabsTrigger>
            </TabsList>
          </Tabs>
          <Select value={preset} onValueChange={(v) => setPreset(v as RangePreset)}>
            <SelectTrigger className="h-9 w-[150px]" aria-label="Date range">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {(Object.keys(RANGE_LABELS) as RangePreset[]).map((k) => (
                <SelectItem key={k} value={k}>
                  {RANGE_LABELS[k]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {preset === 'custom' && (
            <div className="flex items-center gap-1">
              <Input
                type="date"
                aria-label="From"
                className="h-9 w-[150px]"
                value={custom.start}
                onChange={(e) => setCustom({ ...custom, start: e.target.value })}
              />
              <span className="text-sm text-muted-foreground">to</span>
              <Input
                type="date"
                aria-label="To"
                className="h-9 w-[150px]"
                value={custom.end}
                onChange={(e) => setCustom({ ...custom, end: e.target.value })}
              />
            </div>
          )}
          <Select value={workflowId} onValueChange={setWorkflowId}>
            <SelectTrigger className="h-9 w-[190px]" aria-label="Agent">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All agents</SelectItem>
              {agentOptions.map((a) => (
                <SelectItem key={a.id} value={String(a.id)}>
                  {a.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          {scope === 'calls' && (
            <Select value={callType} onValueChange={(v) => setCallType(v as typeof callType)}>
              <SelectTrigger className="h-9 w-[140px]" aria-label="Direction">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All directions</SelectItem>
                <SelectItem value="inbound">Inbound</SelectItem>
                <SelectItem value="outbound">Outbound</SelectItem>
              </SelectContent>
            </Select>
          )}
          <Select value={bucket} onValueChange={(v) => setBucket(v as typeof bucket)}>
            <SelectTrigger className="h-9 w-[130px]" aria-label="Group by">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="auto">Group: auto</SelectItem>
              <SelectItem value="hour">By hour</SelectItem>
              <SelectItem value="day">By day</SelectItem>
              <SelectItem value="week">By week</SelectItem>
              <SelectItem value="month">By month</SelectItem>
            </SelectContent>
          </Select>
          <label className="flex items-center gap-2 px-1 text-sm">
            <Checkbox checked={compare} onCheckedChange={(c) => setCompare(c === true)} />
            Compare to previous period
          </label>
          <div className="ml-auto flex items-center gap-2">
            <SuccessRuleButton
              value={success}
              onChange={updateSuccess}
              dispositions={(report?.dispositions ?? []).map((d) => d.key)}
              fields={report?.fields ?? []}
              description={report?.success_rule.description ?? ''}
            />
            <Button variant="ghost" size="icon" aria-label="Refresh" onClick={() => setReloadKey((k) => k + 1)}>
              <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
            </Button>
          </div>
        </div>

        {report && (
          <p className="-mt-3 text-xs text-muted-foreground">
            {timezone} · successful = {report.success_rule.description}
            {report.truncated && ' · showing the first 50,000 calls, narrow the range for complete numbers'}
          </p>
        )}

        {error && (
          <div className="rounded-md border border-destructive/40 bg-destructive/5 px-4 py-3 text-sm text-destructive" role="alert">
            {error}
          </div>
        )}

        {!report && loading && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-6">
              {Array.from({ length: 6 }, (_, i) => (
                <Skeleton key={i} className="h-24" />
              ))}
            </div>
            <Skeleton className="h-72" />
          </div>
        )}

        {report && (
          <div className={`space-y-6 transition-opacity ${loading ? 'opacity-60' : ''}`}>
            <KpiTiles
              kpis={report.kpis}
              previous={compare ? report.previous : null}
              scope={scope}
              contentHidden={contentHidden}
            />

            {empty ? (
              <div className="rounded-lg border border-dashed px-6 py-12 text-center">
                <p className="font-medium">No {noun} in this range</p>
                <p className="mt-1 text-sm text-muted-foreground">Pick a wider date range or another agent.</p>
              </div>
            ) : (
              <>
                <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                  <ChartCard title={`${scope === 'chats' ? 'Chats' : 'Calls'} over time`} description="Split by your success rule">
                    <CallsOverTime data={report.timeseries} bucket={bucketKind} />
                  </ChartCard>
                  <ChartCard title="Success rate over time">
                    <SuccessRateOverTime data={report.timeseries} bucket={bucketKind} />
                  </ChartCard>
                  <ChartCard title="Response latency" description="Caller stops talking → agent starts speaking">
                    <LatencyOverTime data={report.timeseries} bucket={bucketKind} />
                  </ChartCard>
                  <ChartCard title="Minutes used">
                    <MinutesOverTime data={report.timeseries} bucket={bucketKind} />
                  </ChartCard>
                </div>

                <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
                  <ChartCard title="How calls ended">
                    <BarList items={report.end_reasons} />
                  </ChartCard>
                  <ChartCard title="Dispositions">
                    <BarList items={report.dispositions} />
                  </ChartCard>
                  {!contentHidden ? (
                    <ChartCard title="Caller sentiment" description="From the QA node, when it is on">
                      <BarList
                        items={report.sentiment}
                        colorFor={(k) => SENTIMENT_COLOR[k] ?? 'var(--viz-neutral)'}
                      />
                    </ChartCard>
                  ) : (
                    <ChartCard title="Call tags">
                      <BarList items={report.tags} />
                    </ChartCard>
                  )}
                  <ChartCard title="Direction">
                    <BarList items={report.call_kinds} />
                  </ChartCard>
                  <ChartCard title="Channel">
                    <BarList items={report.channels} />
                  </ChartCard>
                  <ChartCard title="Call length">
                    <DurationHistogram items={report.duration_distribution} />
                  </ChartCard>
                </div>

                <ChartCard title="Agents" description="Click an agent to show only its calls">
                  <AgentsTable agents={report.agents} showQa={!contentHidden} onPick={(id) => setWorkflowId(String(id))} />
                </ChartCard>

                <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                  <ChartCard title="Latency breakdown" description="Where the response time goes">
                    <LatencyBreakdown latency={report.latency} />
                  </ChartCard>
                  <ChartCard title="Busiest hours" description={`Calls by weekday and hour (${timezone})`}>
                    <BusyHoursHeatmap cells={report.heatmap} />
                  </ChartCard>
                </div>

                {contentHidden ? (
                  <p className="rounded-md border px-4 py-3 text-sm text-muted-foreground">
                    Extracted fields, tool use, sentiment and flow drop-off come from what was said on calls. Your role
                    can see call metadata only.
                  </p>
                ) : (
                  <>
                    <ChartCard title="Post-call data" description="Values your agents extracted, like booked yes/no or interest level">
                      <FieldsExplorer fields={report.fields} total={report.kpis.total_calls} />
                    </ChartCard>
                    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                      <ChartCard title="Where calls end" description="Last flow step reached, and hang-ups there">
                        <NodesTable nodes={report.nodes} />
                      </ChartCard>
                      <ChartCard title="Tool calls" description="A result containing “error” counts as looks failed">
                        <ToolsTable tools={report.tools} />
                      </ChartCard>
                    </div>
                    {report.tags.length > 0 && (
                      <ChartCard title="Call tags">
                        <BarList items={report.tags} limit={12} />
                      </ChartCard>
                    )}
                  </>
                )}
              </>
            )}
          </div>
        )}
      </div>
    </PageLayout>
  );
}

// YourVoiceOS analytics (add-on): the read-only /api/v1/analytics routes.
import {
  exportAnalyticsCsvApiV1AnalyticsExportCsvGet,
  getAnalyticsReportApiV1AnalyticsReportGet,
} from '@/client/sdk.gen';
import { detailFromError } from '@/lib/apiError';

export type SuccessMode = 'auto' | 'dispositions' | 'field';

export interface AnalyticsQuery {
  start: string; // YYYY-MM-DD, inclusive
  end: string; // YYYY-MM-DD, inclusive
  timezone: string;
  workflowId?: number;
  scope: 'calls' | 'chats';
  callType?: 'inbound' | 'outbound';
  bucket?: 'hour' | 'day' | 'week' | 'month';
  compare?: boolean;
  successMode: SuccessMode;
  successValues: string[];
  successField: string;
  successMinSeconds: number;
}

export interface Kpis {
  total_calls: number;
  connected_calls: number;
  connect_rate: number | null;
  successful_calls: number;
  success_rate: number | null;
  total_minutes: number;
  avg_duration_seconds: number | null;
  median_duration_seconds: number | null;
  transfers: number;
  transfer_rate: number | null;
  voicemails: number;
  voicemail_rate: number | null;
  errors: number;
  error_rate: number | null;
  latency_avg_ms: number | null;
  latency_p50_ms: number | null;
  latency_p90_ms: number | null;
  latency_p99_ms: number | null;
  peak_concurrency: number;
  qa_scored_calls: number | null;
  avg_qa_score: number | null;
  sentiment_rated_calls: number | null;
  positive_sentiment_rate: number | null;
  negative_sentiment_rate: number | null;
  tool_calls: number | null;
  tool_failures: number | null;
  dograh_tokens: number | null;
}

export interface Slice {
  key: string;
  label: string;
  count: number;
  percentage: number;
}

export interface SeriesPoint {
  bucket_start: string;
  calls: number;
  connected: number;
  successful: number;
  unsuccessful: number;
  success_rate: number | null;
  minutes: number;
  avg_duration_seconds: number | null;
  latency_p50_ms: number | null;
  latency_p90_ms: number | null;
  transfers: number;
  voicemails: number;
  errors: number;
}

export interface AgentRow {
  workflow_id: number;
  name: string;
  calls: number;
  connected: number;
  successful: number;
  success_rate: number | null;
  minutes: number;
  avg_duration_seconds: number | null;
  latency_p50_ms: number | null;
  latency_p90_ms: number | null;
  transfers: number;
  voicemails: number;
  errors: number;
  avg_qa_score: number | null;
  versions: number;
}

export interface LatencyStats {
  samples: number;
  avg_ms: number | null;
  p50_ms: number | null;
  p90_ms: number | null;
}

export interface FieldSummary {
  name: string;
  type: 'boolean' | 'number' | 'text';
  filled: number;
  fill_rate: number | null;
  distinct_values: number;
  top_values: { value: string; count: number }[];
  number_stats: { avg: number; min: number; max: number; sum: number } | null;
}

export interface AnalyticsReport {
  range: { start: string; end: string; timezone: string; bucket: 'hour' | 'day' | 'week' | 'month' };
  scope: 'calls' | 'chats';
  truncated: boolean;
  content_hidden: boolean;
  success_rule: { mode: SuccessMode; description: string; values: string[]; field: string };
  kpis: Kpis;
  previous: Kpis | null;
  timeseries: SeriesPoint[];
  end_reasons: Slice[];
  dispositions: Slice[];
  call_kinds: Slice[];
  channels: Slice[];
  sentiment: Slice[];
  tags: Slice[];
  duration_distribution: Slice[];
  heatmap: { weekday: number; hour: number; count: number }[];
  agents: AgentRow[];
  latency: { end_to_end: LatencyStats; stt: LatencyStats; llm: LatencyStats; tts: LatencyStats };
  tools: { name: string; calls: number; failures: number; failure_rate: number | null }[];
  nodes: { node: string; reached: number; ended_here: number; hangups_here: number; hangup_rate: number | null }[];
  fields: FieldSummary[];
}

function toQuery(q: AnalyticsQuery) {
  const query: {
    start: string;
    end: string;
    timezone: string;
    scope: string;
    success_mode: string;
    success_min_seconds: number;
    workflow_id?: number;
    call_type?: string;
    bucket?: string;
    compare?: boolean;
    success_values?: string;
    success_field?: string;
  } = {
    start: q.start,
    end: q.end,
    timezone: q.timezone,
    scope: q.scope,
    success_mode: q.successMode,
    success_min_seconds: q.successMinSeconds,
  };
  if (q.workflowId) query.workflow_id = q.workflowId;
  if (q.callType) query.call_type = q.callType;
  if (q.bucket) query.bucket = q.bucket;
  if (q.compare === false) query.compare = false;
  if (q.successMode === 'dispositions' && q.successValues.length) {
    query.success_values = q.successValues.join(',');
  }
  if (q.successMode === 'field' && q.successField) query.success_field = q.successField;
  return query;
}

export async function fetchAnalyticsReport(
  q: AnalyticsQuery,
  signal?: AbortSignal,
): Promise<AnalyticsReport> {
  const response = await getAnalyticsReportApiV1AnalyticsReportGet({ query: toQuery(q), signal });
  if (response.error || !response.data) {
    throw new Error(detailFromError(response.error, 'Could not load analytics'));
  }
  return response.data as unknown as AnalyticsReport;
}

export async function downloadAnalyticsCsv(q: AnalyticsQuery): Promise<void> {
  const query = toQuery(q);
  delete query.compare;
  delete query.bucket;
  const response = await exportAnalyticsCsvApiV1AnalyticsExportCsvGet({ query, parseAs: 'blob' });
  if (response.error || !response.data) {
    throw new Error(detailFromError(response.error, 'Could not export calls'));
  }
  const blob = response.data as unknown as Blob;
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `voice-os-calls-${q.start}-to-${q.end}.csv`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { beforeEach, expect, it, vi } from 'vitest';

import AnalyticsPage from './page';

// jsdom has no ResizeObserver; recharts' ResponsiveContainer needs one.
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver;

const mocks = vi.hoisted(() => ({
  auth: { isAuthenticated: true, loading: false },
  can: vi.fn(() => true),
  report: vi.fn(),
  csv: vi.fn(),
  preferences: vi.fn(),
  workflows: vi.fn(),
}));

vi.mock('@/client/sdk.gen', () => ({
  getAnalyticsReportApiV1AnalyticsReportGet: mocks.report,
  exportAnalyticsCsvApiV1AnalyticsExportCsvGet: mocks.csv,
  getPreferencesApiV1OrganizationsPreferencesGet: mocks.preferences,
  getWorkflowOptionsApiV1OrganizationsReportsWorkflowsGet: mocks.workflows,
}));
vi.mock('@/lib/auth', () => ({ useAuth: () => mocks.auth }));
vi.mock('@/context/AccessContext', () => ({ useAccess: () => ({ can: mocks.can }) }));
vi.mock('@/components/layout/PageLayout', () => ({
  PageLayout: ({ title, actions, children }: { title: ReactNode; actions: ReactNode; children: ReactNode }) => (
    <main>
      <h1>{title}</h1>
      {actions}
      {children}
    </main>
  ),
}));

const kpis = {
  total_calls: 12,
  connected_calls: 10,
  connect_rate: 83.3,
  successful_calls: 6,
  success_rate: 50,
  total_minutes: 21.5,
  avg_duration_seconds: 95,
  median_duration_seconds: 80,
  transfers: 1,
  transfer_rate: 8.3,
  voicemails: 2,
  voicemail_rate: 16.7,
  errors: 0,
  error_rate: 0,
  latency_avg_ms: 1300,
  latency_p50_ms: 1200,
  latency_p90_ms: 2100,
  latency_p99_ms: 2500,
  peak_concurrency: 3,
  qa_scored_calls: 4,
  avg_qa_score: 8.25,
  sentiment_rated_calls: 4,
  positive_sentiment_rate: 75,
  negative_sentiment_rate: 25,
  tool_calls: 5,
  tool_failures: 1,
  dograh_tokens: null,
};

function report(overrides: Record<string, unknown> = {}) {
  return {
    range: { start: '', end: '', timezone: 'Asia/Kolkata', bucket: 'day' },
    scope: 'calls',
    truncated: false,
    content_hidden: false,
    success_rule: { mode: 'auto', description: 'Connected, lasted at least 30s', values: [], field: '' },
    kpis,
    previous: { ...kpis, total_calls: 6, success_rate: 40 },
    timeseries: [],
    end_reasons: [{ key: 'user_hangup', label: 'Caller hung up', count: 7, percentage: 58.3 }],
    dispositions: [{ key: 'BOOKED', label: 'BOOKED', count: 6, percentage: 50 }],
    call_kinds: [],
    channels: [],
    sentiment: [],
    tags: [],
    duration_distribution: [],
    heatmap: [],
    agents: [
      {
        workflow_id: 4,
        name: 'Aria',
        calls: 12,
        connected: 10,
        successful: 6,
        success_rate: 50,
        minutes: 21.5,
        avg_duration_seconds: 95,
        latency_p50_ms: 1200,
        latency_p90_ms: 2100,
        transfers: 1,
        voicemails: 2,
        errors: 0,
        avg_qa_score: 8.25,
        versions: 2,
      },
    ],
    latency: {
      end_to_end: { samples: 30, avg_ms: 1300, p50_ms: 1200, p90_ms: 2100 },
      stt: { samples: 0, avg_ms: null, p50_ms: null, p90_ms: null },
      llm: { samples: 30, avg_ms: 500, p50_ms: 450, p90_ms: 900 },
      tts: { samples: 30, avg_ms: 250, p50_ms: 220, p90_ms: 400 },
    },
    tools: [],
    nodes: [],
    fields: [
      {
        name: 'appointment_booked',
        type: 'boolean',
        filled: 10,
        fill_rate: 83.3,
        distinct_values: 2,
        top_values: [
          { value: 'Yes', count: 6 },
          { value: 'No', count: 4 },
        ],
        number_stats: null,
      },
    ],
    ...overrides,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  window.localStorage.clear();
  mocks.can.mockReturnValue(true);
  mocks.preferences.mockResolvedValue({ data: { timezone: 'Asia/Kolkata' } });
  mocks.workflows.mockResolvedValue({ data: [{ id: 4, name: 'Aria' }] });
  mocks.report.mockResolvedValue({ data: report() });
});

it('loads the last 7 days in the workspace timezone and shows the numbers', async () => {
  render(<AnalyticsPage />);
  expect((await screen.findAllByText('50%')).length).toBeGreaterThan(0);
  const query = mocks.report.mock.calls[0][0].query;
  expect(query.timezone).toBe('Asia/Kolkata');
  expect(query.scope).toBe('calls');
  expect(query.success_mode).toBe('auto');
  const days = (Date.parse(query.end) - Date.parse(query.start)) / 86_400_000;
  expect(days).toBe(6);
  expect(screen.getAllByText('1.20 s').length).toBeGreaterThan(0);
  expect(screen.getByText('8.3/10')).toBeTruthy();
  expect(screen.getByText('Caller hung up')).toBeTruthy();
  expect(screen.getAllByText('appointment_booked').length).toBeGreaterThan(0);
  expect(screen.getByText('Export CSV')).toBeTruthy();
  // Total calls doubled vs the previous period.
  expect(screen.getByText('+100%')).toBeTruthy();
});

it('hides content sections and export for metadata-only members', async () => {
  mocks.can.mockReturnValue(false);
  mocks.report.mockResolvedValue({
    data: report({ content_hidden: true, fields: [], tools: [], nodes: [] }),
  });
  render(<AnalyticsPage />);
  expect(await screen.findByText(/Your role\s+can see call metadata only/)).toBeTruthy();
  expect(screen.queryByText('Export CSV')).toBeNull();
  expect(screen.queryByText('Avg QA score')).toBeNull();
});

it('switches to chats and shows an empty state', async () => {
  render(<AnalyticsPage />);
  await screen.findAllByText('50%');
  mocks.report.mockResolvedValue({ data: report({ kpis: { ...kpis, total_calls: 0 }, previous: null }) });
  fireEvent.mouseDown(screen.getByRole('tab', { name: 'Chats' }));
  fireEvent.click(screen.getByRole('tab', { name: 'Chats' }));
  await waitFor(() => expect(mocks.report.mock.lastCall?.[0].query.scope).toBe('chats'));
  expect(await screen.findByText('No chats in this range')).toBeTruthy();
});

it('shows the server error', async () => {
  mocks.report.mockResolvedValue({ error: { detail: 'Pick a range of at most 400 days' } });
  render(<AnalyticsPage />);
  expect(await screen.findByRole('alert')).toHaveProperty('textContent', 'Pick a range of at most 400 days');
});

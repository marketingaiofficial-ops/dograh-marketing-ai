import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

import { HomeDashboard } from './HomeDashboard';

const mocks = vi.hoisted(() => ({
    auth: { user: { id: '1' }, loading: false },
    can: vi.fn(), report: vi.fn(), live: vi.fn(), runs: vi.fn(), count: vi.fn(), phones: vi.fn(), wallet: vi.fn(),
}));
vi.mock('@/client/sdk.gen', () => ({
    getOrganizationConcurrentCallsApiV1OrganizationsConcurrentCallsGet: mocks.live,
    getUsageHistoryApiV1OrganizationsUsageRunsGet: mocks.runs,
    getWorkflowCountApiV1WorkflowCountGet: mocks.count,
    listTelephonyConfigurationsApiV1OrganizationsTelephonyConfigsGet: mocks.phones,
    getBillingAccountApiV1YvosBillingAccountGet: mocks.wallet,
}));
vi.mock('@/lib/analyticsApi', () => ({ fetchAnalyticsReport: mocks.report }));
vi.mock('@/app/analytics/components/Charts', () => ({ CallsOverTime: () => <p>chart</p> }));
vi.mock('@/lib/auth', () => ({ useAuth: () => mocks.auth }));
vi.mock('@/context/AccessContext', () => ({ useAccess: () => ({ ready: true, can: mocks.can }) }));
vi.mock('@/hooks/useOrganizationTimezone', () => ({ useOrganizationTimezone: () => 'Asia/Kolkata' }));

const run = {
    id: 9, workflow_id: 4, workflow_name: 'Aria', name: 'x', created_at: '2026-12-29T05:00:00Z', call_duration_seconds: 65,
    call_type: 'inbound', mode: 'vobiz', caller_number: '+911', called_number: '+922',
};
const report = (calls: number) => ({
    kpis: { total_calls: calls, total_minutes: 12.5, avg_duration_seconds: 65 }, previous: { total_calls: 5, total_minutes: 10 }, timeseries: [],
});

beforeEach(() => {
    vi.resetAllMocks();
    mocks.can.mockReturnValue(true);
    mocks.report.mockResolvedValue(report(10));
    mocks.live.mockResolvedValue({ data: { active_calls: 2 } });
    mocks.runs.mockResolvedValue({ data: { runs: [run], total_count: 1 } });
    mocks.count.mockResolvedValue({ data: { active: 1 } });
    mocks.phones.mockResolvedValue({ data: { configurations: [{ phone_number_count: 1 }] } });
    mocks.wallet.mockResolvedValue({ data: { enabled: false } });
});
afterEach(cleanup);

it('shows the week, live calls and the newest calls; no steps when all is set up', async () => {
    render(<HomeDashboard />);
    expect((await screen.findByRole('link', { name: 'Aria' })).getAttribute('href')).toBe('/workflow/4/run/9');
    expect(screen.getByText('Incoming call · +911')).toBeTruthy();
    expect(await screen.findByText('+100% on the week before')).toBeTruthy();
    expect(screen.getByText('chart')).toBeTruthy();
    expect(screen.getByText('Average call')).toBeTruthy();
    expect(screen.queryByText('Get started')).toBeNull();
    expect(screen.queryByText('Wallet balance')).toBeNull();
});

it('shows what the wallet has left, and says when it is empty', async () => {
    mocks.wallet.mockResolvedValue({ data: { enabled: true, balance_paise: 60000, plan: { price_per_minute_paise: 600 } } });
    render(<HomeDashboard />);
    expect(await screen.findByText('About 100 min left')).toBeTruthy();
    expect(screen.queryByRole('alert')).toBeNull();
    cleanup();
    mocks.wallet.mockResolvedValue({ data: { enabled: true, paused: true, balance_paise: 0 } });
    render(<HomeDashboard />);
    expect((await screen.findByRole('alert')).textContent).toContain('new calls are paused');
});

it('guides a new workspace', async () => {
    mocks.count.mockResolvedValue({ data: { active: 0 } });
    mocks.runs.mockResolvedValue({ data: { runs: [], total_count: 0 } });
    mocks.phones.mockResolvedValue({ data: { configurations: [{ phone_number_count: 0 }] } });
    mocks.report.mockResolvedValue(report(0));
    render(<HomeDashboard />);
    expect(await screen.findByText('0 of 3 done')).toBeTruthy();
    expect(await screen.findByText('No calls in the last 7 days.')).toBeTruthy();
});

it('keeps the rest when one part fails, and does not guess at unfinished steps', async () => {
    mocks.report.mockRejectedValue(new Error('down'));
    mocks.count.mockResolvedValue({ error: { detail: 'down' } });
    render(<HomeDashboard />);
    expect(await screen.findByText(/Could not load this/)).toBeTruthy();
    expect(screen.getByRole('link', { name: 'Aria' })).toBeTruthy();
    expect(screen.queryByText('Get started')).toBeNull();
});

it('asks for nothing the role may not see', async () => {
    mocks.can.mockReturnValue(false);
    render(<HomeDashboard />);
    await waitFor(() => expect(mocks.can).toHaveBeenCalled());
    for (const ask of [mocks.report, mocks.live, mocks.runs, mocks.count, mocks.phones, mocks.wallet]) expect(ask).not.toHaveBeenCalled();
    expect(screen.queryByText('Last 7 days')).toBeNull();
});

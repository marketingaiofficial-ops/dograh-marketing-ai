import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { beforeEach, expect, it, vi } from 'vitest';

import AuditLogsPage from './page';

const mocks = vi.hoisted(() => ({
    auth: { user: { id: '1' }, loading: false },
    can: vi.fn(() => true),
    list: vi.fn(),
    filters: vi.fn(),
    exports: vi.fn(),
    csv: vi.fn(),
    detail: vi.fn(),
}));

vi.mock('@/client/sdk.gen', () => ({
    listAuditLogsApiV1AuditLogsGet: mocks.list,
    auditLogFiltersApiV1AuditLogsFiltersGet: mocks.filters,
    listAuditExportsApiV1AuditLogsExportsGet: mocks.exports,
    exportAuditLogsApiV1AuditLogsExportCsvGet: mocks.csv,
    getAuditLogApiV1AuditLogsLogIdGet: mocks.detail,
}));
vi.mock('@/lib/auth', () => ({ useAuth: () => mocks.auth }));
vi.mock('@/context/AccessContext', () => ({ useAccess: () => ({ ready: true, can: mocks.can }) }));
vi.mock('@/hooks/useOrganizationTimezone', () => ({ useOrganizationTimezone: () => 'Asia/Kolkata' }));
vi.mock('@/components/layout/PageLayout', () => ({
    PageLayout: ({ title, actions, children }: { title: ReactNode; actions?: ReactNode; children: ReactNode }) => (
        <main><h1>{title}</h1>{actions}{children}</main>
    ),
}));

const entry = {
    id: 7,
    created_at: '2026-12-26T02:28:00Z',
    module: 'agents',
    module_label: 'Agents',
    action: 'updated',
    action_label: 'Updated',
    resource_id: '2',
    resource_name: 'Aria',
    user_id: 1,
    user_email: 'marl@example.com',
    source: 'dashboard',
    source_label: 'Dashboard',
    api_key_prefix: null,
};

beforeEach(() => {
    vi.resetAllMocks();
    mocks.can.mockReturnValue(true);
    mocks.list.mockResolvedValue({ data: { items: [entry], total: 41, page: 1, page_size: 20 } });
    mocks.filters.mockResolvedValue({ data: { users: [], modules: [], actions: [] } });
    mocks.exports.mockResolvedValue({ data: { items: [] } });
});

it('shows who changed what and when, in the workspace timezone', async () => {
    render(<AuditLogsPage />);
    expect(await screen.findByText('Aria')).toBeDefined();
    expect(screen.getByText('marl@example.com')).toBeDefined();
    expect(screen.getByText('Dec 26, 2026')).toBeDefined();
    expect(screen.getByText(/at 7:58 AM/)).toBeDefined();
    expect(screen.getByText('Page 1 of 3')).toBeDefined();
});

it('opens an entry with its old and new values', async () => {
    mocks.detail.mockResolvedValue({
        data: {
            ...entry,
            ip_address: '203.0.113.9',
            user_agent: null,
            changes: [
                { field: 'Step “Greeting” › Prompt', before: 'Say hello', after: 'Say namaste', secret: false },
                { field: 'Api key', before: '(hidden)', after: '(hidden)', secret: true },
            ],
        },
    });
    render(<AuditLogsPage />);
    fireEvent.click(await screen.findByRole('button', { name: 'View details: Updated Aria' }));
    expect(await screen.findByText('Say namaste')).toBeDefined();
    expect(screen.getByText('Say hello')).toBeDefined();
    expect(screen.getByLabelText('Secret value, hidden')).toBeDefined();
    expect(mocks.detail).toHaveBeenCalledWith({ path: { log_id: 7 } });
});

it('goes back to the first page when a filter changes', async () => {
    render(<AuditLogsPage />);
    await screen.findByText('Aria');
    fireEvent.click(screen.getByRole('button', { name: 'Next page' }));
    await waitFor(() => expect(mocks.list.mock.lastCall?.[0].query.page).toBe(2));
    fireEvent.change(screen.getByLabelText('Search by name or ID'), { target: { value: 'aria' } });
    await waitFor(() => expect(mocks.list.mock.lastCall?.[0].query).toMatchObject({ search: 'aria', page: 1 }));
});

it('shows a server error instead of an empty list', async () => {
    mocks.list.mockResolvedValue({ error: { detail: 'Pick a range of at most 400 days' } });
    render(<AuditLogsPage />);
    expect((await screen.findByRole('alert')).textContent).toBe('Pick a range of at most 400 days');
});

it('tells Developers and Members it is for Admins, without asking for the log', async () => {
    mocks.can.mockReturnValue(false);
    render(<AuditLogsPage />);
    expect(screen.getByText(/Only Admins of this workspace/)).toBeDefined();
    expect(mocks.list).not.toHaveBeenCalled();
});

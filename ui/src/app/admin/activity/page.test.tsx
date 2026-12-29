import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

import AdminActivityPage from './page';

const mocks = vi.hoisted(() => ({ list: vi.fn(), filters: vi.fn(), customers: vi.fn(), one: vi.fn() }));
vi.mock('@/client/sdk.gen', () => ({
    adminActivityApiV1YvosAdminActivityGet: mocks.list,
    adminActivityFiltersApiV1YvosAdminActivityFiltersGet: mocks.filters,
    adminListCustomersApiV1YvosAdminCustomersGet: mocks.customers,
    getAuditLogApiV1AuditLogsLogIdGet: mocks.one,
}));
vi.mock('next/navigation', () => {
    const params = new URLSearchParams('customer=2');
    return { useSearchParams: () => params };
});

const entry = {
    id: 7, created_at: '2026-12-29T02:28:00Z', module: 'team', module_label: 'Team', action: 'invited', action_label: 'Invited',
    resource_id: '2', resource_name: 'asha@example.com', user_id: 1, user_email: 'boss@example.com', source: 'dashboard',
    source_label: 'Dashboard', api_key_prefix: null, ip_address: '1.2.3.4', user_agent: null,
    changes: [{ field: 'Role', before: null, after: 'admin', secret: false }], organization_id: 2, organization_name: 'Patel Realty',
};

beforeEach(() => {
    vi.resetAllMocks();
    mocks.list.mockResolvedValue({ data: { entries: [entry], total: 1 } });
    mocks.filters.mockResolvedValue({ data: { modules: [{ value: 'team', label: 'Team' }], actions: [], sources: [] } });
    mocks.customers.mockResolvedValue({ data: [{ organization_id: 2, name: 'Patel Realty' }] });
});

it('starts on the customer from the link and filters on the server', async () => {
    render(<AdminActivityPage />);
    expect(await screen.findByText('asha@example.com')).toBeTruthy();
    expect(mocks.list.mock.calls[0][0].query).toMatchObject({ organization_id: 2, offset: 0 });
    await screen.findByRole('option', { name: 'Team' });
    fireEvent.change(screen.getByLabelText('Area'), { target: { value: 'team' } });
    await waitFor(() => expect(mocks.list.mock.lastCall?.[0].query).toMatchObject({ module: 'team', organization_id: 2 }));
    fireEvent.click(screen.getByRole('button', { name: 'Clear' }));
    await waitFor(() => expect(mocks.list.mock.lastCall?.[0].query).not.toHaveProperty('organization_id'));
});

it('opens an entry without asking the workspace log, which has only the own workspace', async () => {
    render(<AdminActivityPage />);
    fireEvent.click(await screen.findByRole('button', { name: /View details/ }));
    expect(await screen.findByText('Role')).toBeTruthy();
    expect(screen.getByText('1.2.3.4')).toBeTruthy();
    expect(mocks.one).not.toHaveBeenCalled();
});

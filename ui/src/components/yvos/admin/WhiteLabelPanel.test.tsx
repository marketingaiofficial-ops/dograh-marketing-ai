import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { WhiteLabelPanel } from './WhiteLabelPanel';

const mocks = vi.hoisted(() => ({
    mine: vi.fn(), all: vi.fn(), plans: vi.fn(), give: vi.fn(), users: vi.fn(), invoices: vi.fn(), domain: vi.fn(), add: vi.fn(), adjust: vi.fn(),
}));

vi.mock('@/lib/auth', () => {
    const auth = { user: { id: 1 }, loading: false };
    return { useAuth: () => auth };
});
vi.mock('@/client/sdk.gen', () => ({
    adminWhiteLabelCustomersApiV1YvosAdminWhiteLabelCustomersGet: mocks.mine,
    adminListCustomersApiV1YvosAdminCustomersGet: mocks.all,
    adminListPlansApiV1YvosAdminPlansGet: mocks.plans,
    adminSetWhiteLabelApiV1YvosAdminCustomersOrganizationIdWhiteLabelPut: mocks.give,
    adminUsersApiV1YvosAdminUsersGet: mocks.users,
    adminInvoicesApiV1YvosAdminInvoicesGet: mocks.invoices,
    adminCheckDomainApiV1YvosAdminCustomersOrganizationIdDomainCheckGet: mocks.domain,
    adminAddCustomerApiV1YvosAdminCustomersPost: mocks.add,
    adminAdjustBalanceApiV1YvosAdminCustomersOrganizationIdAdjustPost: mocks.adjust,
}));

const base = { members: 2, billing_enabled: false, calls_this_period: 0, seconds_this_period: 0 };
const patel = {
    ...base, organization_id: 3, name: 'Patel Realty', white_label: true, owner_email: 'p@patel.in', brand_name: 'Patel Voice',
    custom_domain: 'app.patel.in', billing_enabled: true, plan_id: 1, plan_name: 'Standard', own_price_paise: 500, balance_paise: 25000,
};
const shop = { ...base, organization_id: 4, name: 'Corner Shop', owner_email: 's@shop.in' };
const gone = { ...base, organization_id: 5, name: 'Gone Ltd', deleted: true };

const tab = async (name: string) => {
    // Radix tabs open on mouse down.
    await act(async () => { fireEvent.mouseDown(screen.getByRole('tab', { name }), { button: 0 }); });
};

describe('Whitelabel section', () => {
    beforeEach(() => {
        vi.clearAllMocks();
        mocks.mine.mockResolvedValue({ data: [patel] });
        mocks.all.mockResolvedValue({ data: [patel, shop, gone] });
        mocks.plans.mockResolvedValue({ data: [{ id: 1, name: 'Standard', price_per_minute_paise: 650, is_active: true, is_default: true }] });
        mocks.domain.mockResolvedValue({ data: { domain: 'app.patel.in', status: 'not_found' } });
        mocks.give.mockResolvedValue({ data: {} });
        mocks.users.mockResolvedValue({ data: { total: 1, users: [{ id: 9, email: 'both@x.in', is_superuser: false, workspaces: [
            { organization_id: 3, name: 'Patel Realty', role: 'owner' }, { organization_id: 4, name: 'Corner Shop', role: 'viewer' },
        ] }] } });
        mocks.invoices.mockResolvedValue({ data: { total: 0, invoices: [], online_payments: false } });
    });

    it('shows brand and domain state, and a link to manage the customer', async () => {
        render(<WhiteLabelPanel />);
        expect(await screen.findByText('Patel Voice')).toBeTruthy();
        expect(await screen.findByText('No DNS record yet')).toBeTruthy();
        expect(screen.getByRole('link', { name: 'Manage Patel Realty' }).getAttribute('href')).toBe('/admin/customers/3');
        mocks.domain.mockResolvedValue({ data: { domain: 'app.patel.in', status: 'connected' } });
        fireEvent.click(screen.getByRole('button', { name: 'Check app.patel.in again' }));
        expect(await screen.findByText('Connected')).toBeTruthy();
    });

    it('gives white label only to customers without it', async () => {
        render(<WhiteLabelPanel />);
        fireEvent.click(await screen.findByRole('button', { name: 'Give white label' }));
        const dialog = await screen.findByRole('dialog');
        expect(within(dialog).queryByText('Patel Realty')).toBeNull();
        expect(within(dialog).queryByText('Gone Ltd')).toBeNull();
        fireEvent.click(within(dialog).getByRole('button', { name: 'Give white label to Corner Shop' }));
        await waitFor(() => expect(mocks.give).toHaveBeenCalledWith({ path: { organization_id: 4 }, body: { enabled: true } }));
        await waitFor(() => expect(mocks.mine).toHaveBeenCalledTimes(2));
        expect(screen.queryByRole('dialog')).toBeNull();
    });

    it('keeps the window open when giving fails', async () => {
        mocks.give.mockResolvedValue({ error: { detail: 'No' } });
        render(<WhiteLabelPanel />);
        fireEvent.click(await screen.findByRole('button', { name: 'Give white label' }));
        fireEvent.click(await screen.findByRole('button', { name: 'Give white label to Corner Shop' }));
        await waitFor(() => expect(mocks.give).toHaveBeenCalled());
        expect(screen.getByRole('dialog')).toBeTruthy();
        expect(mocks.mine).toHaveBeenCalledTimes(1);
    });

    it('adds a new customer and gives white label at once, keeping the invite link', async () => {
        mocks.add.mockResolvedValue({ data: { organization_id: 8, name: 'New Co', owner_email: 'n@new.in', invite_url: 'https://x.example/i/1', emailed: false } });
        render(<WhiteLabelPanel />);
        fireEvent.click(await screen.findByRole('button', { name: 'Give white label' }));
        fireEvent.click(await screen.findByRole('button', { name: /Add a new customer/ }));
        fireEvent.change(await screen.findByLabelText('Business name'), { target: { value: 'New Co' } });
        fireEvent.change(screen.getByLabelText("Owner's email"), { target: { value: 'n@new.in' } });
        fireEvent.click(screen.getByRole('button', { name: 'Add customer' }));
        await waitFor(() => expect(mocks.give).toHaveBeenCalledWith({ path: { organization_id: 8 }, body: { enabled: true } }));
        expect(await screen.findByText('New Co is added')).toBeTruthy();
    });

    it('asks before removing', async () => {
        render(<WhiteLabelPanel />);
        fireEvent.click(await screen.findByRole('button', { name: 'Remove white label from Patel Realty' }));
        const dialog = await screen.findByRole('dialog');
        expect(mocks.give).not.toHaveBeenCalled();
        fireEvent.click(within(dialog).getByRole('button', { name: 'Remove' }));
        await waitFor(() => expect(mocks.give).toHaveBeenCalledWith({ path: { organization_id: 3 }, body: { enabled: false } }));
    });

    it('shows users, plans and invoices of white-label customers only', async () => {
        render(<WhiteLabelPanel />);
        await screen.findByText('Patel Voice');
        await tab('Users');
        expect(await screen.findByText('both@x.in')).toBeTruthy();
        expect(mocks.users).toHaveBeenCalledWith({ query: { limit: 50, offset: 0, white_label: true } });
        expect(screen.queryByText(/Corner Shop/)).toBeNull();
        await tab('Plans');
        expect(screen.getByText('(own price)')).toBeTruthy();
        fireEvent.click(screen.getByRole('button', { name: 'Credit' }));
        expect(await screen.findByText('Add or remove credit')).toBeTruthy();
        fireEvent.keyDown(screen.getByRole('dialog'), { key: 'Escape' });
        await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
        fireEvent.change(screen.getByLabelText('Customer'), { target: { value: '3' } });
        await tab('Invoices');
        expect(await screen.findByText('No invoices yet.')).toBeTruthy();
        expect(screen.getByText(/Online payment is not connected yet/)).toBeTruthy();
        expect(mocks.invoices).toHaveBeenCalledWith({ query: { limit: 50, offset: 0, white_label: true, organization_id: 3 } });
    });

    it('says so when nobody has it, and when loading fails', async () => {
        mocks.mine.mockResolvedValue({ data: [] });
        const { unmount } = render(<WhiteLabelPanel />);
        expect(await screen.findByText(/No customer has white label yet/)).toBeTruthy();
        unmount();
        mocks.mine.mockResolvedValue({ error: { detail: 'Server is down' } });
        render(<WhiteLabelPanel />);
        expect(await screen.findByText('Server is down')).toBeTruthy();
    });
});

import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';

import type { PlatformUserOut } from '@/client/types.gen';

import { AddCustomerDialog } from './AddCustomerDialog';
import { UserAccessMenu } from './UserAccessMenu';

const mocks = vi.hoisted(() => ({
    add: vi.fn(), invite: vi.fn(), block: vi.fn(), unblock: vi.fn(), admin: vi.fn(), copy: vi.fn(), success: vi.fn(), error: vi.fn(),
}));
vi.mock('@/client/sdk.gen', () => ({
    adminAddCustomerApiV1YvosAdminCustomersPost: mocks.add,
    adminInviteOwnerApiV1YvosAdminCustomersOrganizationIdOwnerInvitationPost: mocks.invite,
    adminBlockUserApiV1YvosAdminUsersUserIdBlockPost: mocks.block,
    adminUnblockUserApiV1YvosAdminUsersUserIdUnblockPost: mocks.unblock,
    adminSetPlatformAdminApiV1YvosAdminUsersUserIdPlatformAdminPut: mocks.admin,
}));
vi.mock('@/lib/clipboard', () => ({ copyTextToClipboard: mocks.copy }));
vi.mock('sonner', () => ({ toast: { success: mocks.success, error: mocks.error } }));

const person: PlatformUserOut = { id: 5, email: 'p@example.com', workspaces: [] };

beforeEach(() => vi.resetAllMocks());

async function pick(user: PlatformUserOut, item: string) {
    const done = vi.fn();
    render(<UserAccessMenu user={user} onDone={done} />);
    fireEvent.keyDown(screen.getByRole('button', { name: `More for ${user.email}` }), { key: 'Enter' });
    fireEvent.click(await screen.findByRole('menuitem', { name: item }));
    return done;
}

it('blocks only with a reason and refreshes the list', async () => {
    mocks.block.mockResolvedValue({ data: { ok: true } });
    const done = await pick(person, 'Block user');
    const save = (await screen.findByRole('button', { name: 'Block user' })) as HTMLButtonElement;
    expect(save.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: ' spam ' } });
    fireEvent.click(save);
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(mocks.block).toHaveBeenCalledWith({ path: { user_id: 5 }, body: { reason: 'spam' } });
});

it('offers only what fits the person, and shows why a change was refused', async () => {
    mocks.admin.mockResolvedValue({ error: { detail: 'Ask another platform admin.' } });
    const done = await pick({ ...person, is_superuser: true }, 'Remove platform admin');
    expect(screen.queryByRole('menuitem', { name: 'Block user' })).toBeNull();
    fireEvent.click(await screen.findByRole('button', { name: 'Remove platform admin' }));
    await waitFor(() => expect(mocks.error).toHaveBeenCalledWith('Ask another platform admin.'));
    expect(mocks.admin).toHaveBeenCalledWith({ path: { user_id: 5 }, body: { enabled: false } });
    expect(done).not.toHaveBeenCalled();
});

it('unblocks a blocked person', async () => {
    mocks.unblock.mockResolvedValue({ data: { ok: true } });
    const done = await pick({ ...person, blocked_at: '2026-12-29T00:00:00Z' }, 'Unblock user');
    fireEvent.click(await screen.findByRole('button', { name: 'Unblock user' }));
    await waitFor(() => expect(done).toHaveBeenCalled());
});

function fill(name: string, email: string) {
    fireEvent.change(screen.getByLabelText('Business name'), { target: { value: name } });
    fireEvent.change(screen.getByLabelText(/Owner's email/), { target: { value: email } });
    fireEvent.click(screen.getByRole('button', { name: 'Add customer' }));
}

it('adds a customer and gives the invitation link to copy', async () => {
    const invite_url = 'https://voice.example.com/invite/abc';
    mocks.add.mockResolvedValue({ data: { organization_id: 9, name: 'Clinic', owner_email: 'o@example.com', invite_url, emailed: false } });
    render(<AddCustomerDialog open onClose={vi.fn()} onDone={vi.fn()} />);
    fill(' Clinic ', 'o@example.com');
    expect(((await screen.findByLabelText('Invitation link')) as HTMLInputElement).value).toBe(invite_url);
    expect(mocks.add).toHaveBeenCalledWith({ body: { name: 'Clinic', owner_email: 'o@example.com' } });
    fireEvent.click(screen.getByRole('button', { name: 'Copy' }));
    await waitFor(() => expect(mocks.copy).toHaveBeenCalledWith(invite_url));
});

it('explains when the owner already has an account, and keeps the form on an error', async () => {
    mocks.add.mockResolvedValueOnce({ error: { detail: 'This person is blocked.' } });
    render(<AddCustomerDialog open onClose={vi.fn()} onDone={vi.fn()} />);
    fill('Clinic', 'o@example.com');
    expect((await screen.findByRole('alert')).textContent).toBe('This person is blocked.');
    mocks.add.mockResolvedValueOnce({ data: { organization_id: 9, name: 'Clinic', owner_email: 'o@example.com' } });
    fireEvent.click(screen.getByRole('button', { name: 'Add customer' }));
    expect(await screen.findByText(/already has an account/)).toBeTruthy();
    expect(screen.queryByLabelText('Invitation link')).toBeNull();
});

it('makes a new link for an owner who has not joined', async () => {
    mocks.invite.mockResolvedValue({ data: { organization_id: 9, name: 'Clinic', owner_email: 'new@example.com', invite_url: 'https://x/invite/2' } });
    render(<AddCustomerDialog open workspace={{ id: 9, name: 'Clinic', email: 'old@example.com' }} onClose={vi.fn()} onDone={vi.fn()} />);
    const email = screen.getByLabelText(/Owner's email/) as HTMLInputElement;
    expect(email.value).toBe('old@example.com');
    fireEvent.change(email, { target: { value: 'new@example.com' } });
    fireEvent.click(screen.getByRole('button', { name: 'Make link' }));
    await screen.findByLabelText('Invitation link');
    expect(mocks.invite).toHaveBeenCalledWith({ path: { organization_id: 9 }, body: { owner_email: 'new@example.com' } });
});

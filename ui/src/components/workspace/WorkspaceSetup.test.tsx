import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { WorkspaceSetupForm } from './WorkspaceSetupForm';
import { WorkspaceSetupGate } from './WorkspaceSetupGate';

const mocks = vi.hoisted(() => ({
    get: vi.fn(),
    put: vi.fn(),
    skip: vi.fn(),
    replace: vi.fn(),
    pathname: '/workflow/create',
    user: { id: '1' } as { id: string } | null,
}));

vi.mock('next/navigation', () => ({
    useRouter: () => ({ replace: mocks.replace, push: vi.fn() }),
    usePathname: () => mocks.pathname,
}));
vi.mock('@/lib/auth', () => ({ useAuth: () => ({ user: mocks.user, loading: false }) }));
vi.mock('sonner', () => ({ toast: { error: vi.fn() } }));
vi.mock('@/client/sdk.gen', () => ({
    getProfileApiV1WorkspaceProfileGet: mocks.get,
    putProfileApiV1WorkspaceProfilePut: mocks.put,
    skipProfileApiV1WorkspaceProfileSkipPost: mocks.skip,
}));

beforeEach(() => {
    vi.clearAllMocks();
    mocks.pathname = '/workflow/create';
    mocks.user = { id: '1' };
    mocks.get.mockResolvedValue({ data: { profile: null, needs_setup: false } });
    mocks.put.mockResolvedValue({ data: { profile: {}, needs_setup: false } });
    mocks.skip.mockResolvedValue({ data: { profile: { skipped: true }, needs_setup: false } });
});

describe('WorkspaceSetupGate', () => {
    it('sends a brand-new workspace to the setup screen', async () => {
        mocks.get.mockResolvedValue({ data: { profile: null, needs_setup: true } });
        render(<WorkspaceSetupGate />);
        await waitFor(() => expect(mocks.replace).toHaveBeenCalledWith('/workspace/setup'));
    });

    it('leaves existing workspaces where they are', async () => {
        render(<WorkspaceSetupGate />);
        await waitFor(() => expect(mocks.get).toHaveBeenCalled());
        expect(mocks.replace).not.toHaveBeenCalled();
    });

    it('does nothing when the check fails', async () => {
        mocks.get.mockRejectedValue(new Error('down'));
        render(<WorkspaceSetupGate />);
        await waitFor(() => expect(mocks.get).toHaveBeenCalled());
        expect(mocks.replace).not.toHaveBeenCalled();
    });

    it('does not check when signed out or already on the setup screen', () => {
        mocks.user = null;
        render(<WorkspaceSetupGate />);
        mocks.user = { id: '1' };
        mocks.pathname = '/workspace/setup';
        render(<WorkspaceSetupGate />);
        expect(mocks.get).not.toHaveBeenCalled();
    });
});

describe('WorkspaceSetupForm', () => {
    it('step 2 Back returns to step 1 and Skip saves without sources', async () => {
        mocks.get.mockResolvedValue({
            data: { profile: { name: 'Acme', persona: 'other', monthly_minutes: 'under_1k', languages: ['Hindi'] }, needs_setup: false },
        });
        render(<WorkspaceSetupForm />);
        await waitFor(() => expect((screen.getByLabelText('Workspace name') as HTMLInputElement).value).toBe('Acme'));
        fireEvent.click(screen.getByRole('button', { name: 'Continue' }));
        fireEvent.click(screen.getByRole('button', { name: 'Back' }));
        expect((screen.getByLabelText('Workspace name') as HTMLInputElement).value).toBe('Acme');
        fireEvent.click(screen.getByRole('button', { name: 'Continue' }));
        fireEvent.click(screen.getByRole('button', { name: 'Skip' }));
        await waitFor(() => expect(mocks.put).toHaveBeenCalled());
        expect(mocks.put.mock.calls[0][0].body).toMatchObject({ name: 'Acme', heard_from: [] });
        expect(mocks.skip).not.toHaveBeenCalled();
    });

    it('needs a name and a choice, shows a live preview and saves', async () => {
        render(<WorkspaceSetupForm />);
        const button = screen.getByRole('button', { name: 'Continue' });
        expect((button as HTMLButtonElement).disabled).toBe(true);

        fireEvent.change(screen.getByLabelText('Workspace name'), { target: { value: '  Sharma Dental ' } });
        expect(screen.getByTestId('preview-name').textContent).toBe('Sharma Dental');
        fireEvent.click(screen.getByRole('button', { name: /Agency/ }));
        expect((button as HTMLButtonElement).disabled).toBe(true); // minutes not chosen yet
        expect(screen.queryByText('How big is your calling team today?')).toBeNull();
    });

    it('skip saves a skip marker and moves on', async () => {
        render(<WorkspaceSetupForm afterSave="/settings" />);
        fireEvent.click(screen.getByRole('button', { name: 'Skip for now' }));
        await waitFor(() => expect(mocks.skip).toHaveBeenCalled());
        await waitFor(() => expect(mocks.replace).toHaveBeenCalledWith('/settings'));
    });

    it('business adds the calling-team question', () => {
        render(<WorkspaceSetupForm />);
        fireEvent.click(screen.getByRole('button', { name: /Business/ }));
        expect(screen.getByText('How big is your calling team today?')).toBeTruthy();
    });

    it('prefills an existing profile', async () => {
        mocks.get.mockResolvedValue({
            data: { profile: { name: 'Acme', persona: 'agency', monthly_minutes: '1k_5k', languages: ['Tamil'] }, needs_setup: false },
        });
        render(<WorkspaceSetupForm />);
        await waitFor(() => expect((screen.getByLabelText('Workspace name') as HTMLInputElement).value).toBe('Acme'));
        expect(screen.getByRole('button', { name: 'Tamil' }).getAttribute('aria-pressed')).toBe('true');
        expect((screen.getByRole('button', { name: 'Continue' }) as HTMLButtonElement).disabled).toBe(false);
        fireEvent.click(screen.getByRole('button', { name: 'Continue' }));
        // Step 2: how did you hear about us. Continue needs a choice.
        expect(screen.getByText('How did you hear about us?')).toBeTruthy();
        expect(mocks.put).not.toHaveBeenCalled();
        const next = screen.getByRole('button', { name: 'Continue' }) as HTMLButtonElement;
        expect(next.disabled).toBe(true);
        fireEvent.click(screen.getByRole('button', { name: 'YouTube' }));
        expect(next.disabled).toBe(false);
        fireEvent.click(next);
        await waitFor(() => expect(mocks.put).toHaveBeenCalled());
        const body = mocks.put.mock.calls[0][0].body;
        expect(body).toMatchObject({ name: 'Acme', persona: 'agency', monthly_minutes: '1k_5k', languages: ['Tamil'], human_agents: null, heard_from: ['YouTube'] });
        await waitFor(() => expect(mocks.replace).toHaveBeenCalledWith('/after-sign-in'));
    });
});

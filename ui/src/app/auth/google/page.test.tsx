import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const api = vi.hoisted(() => ({ available: vi.fn(), start: vi.fn(), finish: vi.fn(), complete: vi.fn(), link: vi.fn() }));
vi.mock('@/client/sdk.gen', () => ({
    googleAvailableApiV1PublicYvosGoogleGet: api.available,
    googleStartApiV1PublicYvosGoogleStartPost: api.start,
    googleFinishApiV1PublicYvosGoogleFinishPost: api.finish,
    googleCompleteApiV1PublicYvosGoogleCompletePost: api.complete,
    googleLinkApiV1PublicYvosGoogleLinkPost: api.link,
}));
vi.mock('@/components/auth/AuthShell', () => ({ AuthShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));

import { GoogleButton } from '@/components/yvos/GoogleButton';

import GoogleReturnPage from './page';

const go = { assign: vi.fn(), replace: vi.fn() };
const fetchMock = vi.fn();
const at = (path: string) => {
    const url = new URL(path, 'https://app.example.com');
    vi.stubGlobal('location', { ...go, hostname: url.hostname, pathname: url.pathname, search: url.search, hash: url.hash });
};
const session = { data: { token: 't', user: { id: 1 } } };

describe('Google sign-in', () => {
    beforeEach(() => {
        vi.clearAllMocks();
        sessionStorage.clear();
        fetchMock.mockResolvedValue(new Response('{}'));
        vi.stubGlobal('fetch', fetchMock);
        vi.spyOn(window.history, 'replaceState').mockImplementation(() => undefined);
    });

    it('sends only a hash of this browser\'s secret and leaves for Google', async () => {
        at('/auth/login');
        api.available.mockResolvedValue({ data: { available: true } });
        api.start.mockResolvedValue({ data: { url: 'https://accounts.google.com/x' } });
        render(<GoogleButton />);
        fireEvent.click(await screen.findByRole('button', { name: 'Continue with Google' }));
        await waitFor(() => expect(go.assign).toHaveBeenCalledWith('https://accounts.google.com/x'));
        const body = api.start.mock.calls[0][0].body;
        expect(body.host).toBe('app.example.com');
        expect(body.challenge).toMatch(/^[0-9a-f]{64}$/);
        expect(body.challenge).not.toBe(sessionStorage.getItem('yvos_google_secret'));
    });

    it('is not shown until it is set up', async () => {
        at('/auth/login');
        api.available.mockResolvedValue({ data: { available: false } });
        render(<GoogleButton />);
        await waitFor(() => expect(api.available).toHaveBeenCalled());
        expect(screen.queryByRole('button')).toBeNull();
    });

    it('passes Google\'s answer on, then signs in with the ticket', async () => {
        at('/auth/google#state=s1&id_token=abc');
        api.finish.mockResolvedValue({ data: { url: 'https://app.example.com/auth/google?ticket=t1' } });
        const first = render(<GoogleReturnPage />);
        await waitFor(() => expect(go.replace).toHaveBeenCalledWith('https://app.example.com/auth/google?ticket=t1'));
        expect(api.finish).toHaveBeenCalledWith({ body: { state: 's1', id_token: 'abc' } });
        first.unmount();

        at('/auth/google?ticket=t1');
        sessionStorage.setItem('yvos_google_secret', 'mine');
        api.complete.mockResolvedValue(session);
        render(<GoogleReturnPage />);
        await waitFor(() => expect(go.replace).toHaveBeenLastCalledWith('/after-sign-in'));
        expect(api.complete).toHaveBeenCalledWith({ body: { ticket: 't1', verifier: 'mine' } });
        expect(sessionStorage.getItem('yvos_google_secret')).toBeNull();
    });

    it('asks the password once for an account that has one', async () => {
        at('/auth/google?ticket=t1');
        sessionStorage.setItem('yvos_google_secret', 'mine');
        api.complete.mockResolvedValue({ data: { password_for: 'a@b.c', ticket: 't2' } });
        api.link.mockResolvedValueOnce({ error: { detail: 'Wrong password.' } }).mockResolvedValueOnce(session);
        render(<GoogleReturnPage />);
        fireEvent.change(await screen.findByLabelText('Password'), { target: { value: 'nope' } });
        fireEvent.click(screen.getByRole('button', { name: 'Connect Google and sign in' }));
        expect((await screen.findByRole('alert')).textContent).toBe('Wrong password.');
        fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'right' } });
        fireEvent.click(screen.getByRole('button', { name: 'Connect Google and sign in' }));
        await waitFor(() => expect(go.replace).toHaveBeenCalledWith('/after-sign-in'));
        expect(api.link).toHaveBeenLastCalledWith({ body: { ticket: 't2', verifier: 'mine', password: 'right' } });
    });

    it('stops when it did not start in this browser', async () => {
        at('/auth/google?ticket=t1');
        render(<GoogleReturnPage />);
        expect((await screen.findByRole('alert')).textContent).toContain('start the Google sign-in again');
        expect(api.complete).not.toHaveBeenCalled();
    });
});

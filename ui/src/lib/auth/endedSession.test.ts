import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { Client } from '@/client/client';

import { watchForEndedSession } from './endedSession';

type OnResponse = (response: Response, request: Request) => Response;

function watchedClient(): OnResponse {
    let hook: OnResponse | undefined;
    watchForEndedSession({ interceptors: { response: { use: (fn: OnResponse) => { hook = fn; } } } } as unknown as Client);
    return hook!;
}

const request = (token = 'abc') => new Request('https://api.example.com/api/v1/x', { headers: { Authorization: `Bearer ${token}` } });
const refusal = () => new Response('{}', { status: 401 });
const flush = () => new Promise((r) => setTimeout(r, 0));

describe('watchForEndedSession', () => {
    const replace = vi.fn();
    const fetchMock = vi.fn();
    beforeEach(() => {
        replace.mockReset();
        fetchMock.mockReset();
        vi.stubGlobal('fetch', fetchMock);
        vi.stubGlobal('location', { replace });
        document.cookie = 'yvos_login_as=; max-age=0';
    });

    it('goes to the sign-in page when the session itself is refused', async () => {
        fetchMock.mockResolvedValueOnce(refusal()).mockResolvedValueOnce(new Response('{}'));
        const hook = watchedClient();
        hook(refusal(), request());
        hook(refusal(), request());
        await flush();
        expect(String(fetchMock.mock.calls[0][0])).toBe('https://api.example.com/api/v1/user/access');
        expect(fetchMock.mock.calls[1][0]).toBe('/api/auth/logout');
        expect(fetchMock).toHaveBeenCalledTimes(2);
        expect(replace).toHaveBeenCalledWith('/auth/login');
    });

    it('brings an admin back when "Log in as" has ended', async () => {
        document.cookie = 'yvos_login_as=a%40b.c';
        fetchMock.mockResolvedValueOnce(refusal()).mockResolvedValueOnce(new Response('{}'));
        watchedClient()(refusal(), request());
        await flush();
        expect(fetchMock.mock.calls[1][0]).toBe('/api/auth/login-as/return');
        expect(replace).toHaveBeenCalledWith('/admin/users');
    });

    it('stays when only that one request was refused, or the check fails', async () => {
        fetchMock.mockResolvedValueOnce(new Response('{}'));
        watchedClient()(refusal(), request());
        await flush();
        fetchMock.mockRejectedValueOnce(new Error('offline'));
        watchedClient()(refusal(), request());
        await flush();
        watchedClient()(new Response('{}', { status: 403 }), request());
        watchedClient()(refusal(), request(''));
        await flush();
        expect(fetchMock).toHaveBeenCalledTimes(2);
        expect(replace).not.toHaveBeenCalled();
    });
});

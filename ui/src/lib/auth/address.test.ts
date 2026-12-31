// @vitest-environment node
import { NextRequest } from 'next/server';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const cookieStore = { get: vi.fn((name: string) => ({ value: name.endsWith('user') ? '{"id":1}' : 'tok' })), set: vi.fn() };
vi.mock('next/headers', () => ({ cookies: vi.fn(async () => cookieStore) }));
vi.mock('@/lib/auth/config', () => ({ getAuthProvider: vi.fn(async () => 'local') }));

import { GET } from '@/app/api/auth/oss/route';

import { checkSignInAddress } from './address';

const request = () => new NextRequest('http://ui:3010/api/auth/oss', { headers: { host: 'app.acme.in' } });
const backend = vi.fn();

describe('which address an account may use', () => {
    beforeEach(() => {
        cookieStore.set.mockClear();
        backend.mockReset();
        vi.stubGlobal('fetch', backend);
    });
    afterEach(() => vi.unstubAllGlobals());

    it('asks about the address the page is open on', async () => {
        backend.mockResolvedValue(Response.json({ allowed: false, detail: 'no' }));
        expect(await checkSignInAddress(request(), 'tok')).toEqual({ allowed: false, detail: 'no' });
        const [url, init] = backend.mock.calls[0];
        expect(url).toMatch(/\/api\/v1\/yvos\/sign-in-address$/);
        expect(init.headers.Authorization).toBe('Bearer tok');
        expect(JSON.parse(init.body)).toEqual({ host: 'app.acme.in' });
    });

    it('locks nobody out when the API is away or answers something else', async () => {
        backend.mockRejectedValueOnce(new Error('away'));
        expect((await checkSignInAddress(request(), 'tok')).allowed).toBe(true);
        backend.mockResolvedValueOnce(new Response('', { status: 500 }));
        expect((await checkSignInAddress(request(), 'tok')).allowed).toBe(true);
        backend.mockResolvedValueOnce(new Response('<html>'));
        expect((await checkSignInAddress(request(), 'tok')).allowed).toBe(true);
    });

    it('ends an open session that does not belong here, and keeps the others', async () => {
        backend.mockResolvedValueOnce(Response.json({ allowed: true }));
        const kept = await GET(request());
        expect((await kept.json()).token).toBe('tok');
        expect(cookieStore.set).not.toHaveBeenCalled();

        backend.mockResolvedValueOnce(Response.json({ allowed: false }));
        const ended = await GET(request());
        expect(ended.status).toBe(401);
        expect(await ended.json()).not.toHaveProperty('token');
        expect(cookieStore.set.mock.calls.map(([, value, options]) => [value, options.maxAge])).toEqual([['', 0], ['', 0]]);
    });
});

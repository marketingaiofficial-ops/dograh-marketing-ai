// @vitest-environment node
import { NextRequest } from 'next/server';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const jar = new Map<string, string>();
const cookieStore = {
  get: vi.fn((name: string) => (jar.has(name) ? { name, value: jar.get(name) } : undefined)),
  set: vi.fn((name: string, value: string) => {
    jar.set(name, value);
  }),
};

vi.mock('next/headers', () => ({
  cookies: vi.fn(async () => cookieStore),
}));

import { OSS_TOKEN_COOKIE, OSS_USER_COOKIE } from '@/lib/auth/cookies';
import { ADMIN_TOKEN_COOKIE, ADMIN_USER_COOKIE, LOGIN_AS_COOKIE } from '@/lib/auth/loginAsCookies';

import { POST as returnToAdmin } from './return/route';
import { POST as loginAs } from './route';

function post(url: string, body?: unknown) {
  return new NextRequest(url, {
    method: 'POST',
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

const session = { token: 'user-token', user: { id: 7, email: 'u@example.com' }, expires_in: 7200 };

describe('admin "Log in as" cookies', () => {
  beforeEach(() => {
    jar.clear();
    jar.set(OSS_TOKEN_COOKIE, 'admin-token');
    jar.set(OSS_USER_COOKIE, '{"id":1}');
  });

  it('keeps the admin session aside and restores it', async () => {
    expect((await loginAs(post('http://localhost:3010/api/auth/login-as', session))).status).toBe(200);
    expect(jar.get(OSS_TOKEN_COOKIE)).toBe('user-token');
    expect(jar.get(ADMIN_TOKEN_COOKIE)).toBe('admin-token');
    expect(jar.get(ADMIN_USER_COOKIE)).toBe('{"id":1}');
    expect(jar.get(LOGIN_AS_COOKIE)).toBe('u@example.com');

    // A second "Log in as" never overwrites the saved admin session.
    await loginAs(post('http://localhost:3010/api/auth/login-as', { ...session, token: 'other' }));
    expect(jar.get(ADMIN_TOKEN_COOKIE)).toBe('admin-token');

    await returnToAdmin(post('http://localhost:3010/api/auth/login-as/return'));
    expect(jar.get(OSS_TOKEN_COOKIE)).toBe('admin-token');
    expect(jar.get(ADMIN_TOKEN_COOKIE)).toBe('');
    expect(jar.get(LOGIN_AS_COOKIE)).toBe('');
  });

  it('needs a signed-in browser', async () => {
    jar.clear();
    expect((await loginAs(post('http://localhost:3010/api/auth/login-as', session))).status).toBe(400);
  });

  it('signs out when there is no admin session to return to', async () => {
    await returnToAdmin(post('http://localhost:3010/api/auth/login-as/return'));
    expect(jar.get(OSS_TOKEN_COOKIE)).toBe('');
  });
});

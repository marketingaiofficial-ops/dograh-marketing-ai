// YourVoiceOS (fork, add-only): switch the browser to a session the platform
// admin opened as another user, keeping the admin's own session aside.

import { cookies } from 'next/headers';
import { NextRequest, NextResponse } from 'next/server';

import { OSS_TOKEN_COOKIE, OSS_USER_COOKIE, sessionCookieOptions } from '@/lib/auth/cookies';
import { ADMIN_TOKEN_COOKIE, ADMIN_USER_COOKIE, LOGIN_AS_COOKIE } from '@/lib/auth/loginAsCookies';

export async function POST(request: NextRequest) {
  const { token, user, expires_in } = await request.json();
  const cookieStore = await cookies();
  const current = cookieStore.get(OSS_TOKEN_COOKIE)?.value;
  if (!token || !user || !current) {
    return NextResponse.json({ error: 'Missing session' }, { status: 400 });
  }
  const maxAge = Math.max(60, Math.min(Number(expires_in) || 7200, 7200));
  const options = sessionCookieOptions(request, maxAge);

  // Keep the admin's own session only the first time (never overwrite it
  // with another looked-at user's session).
  if (!cookieStore.get(ADMIN_TOKEN_COOKIE)?.value) {
    cookieStore.set(ADMIN_TOKEN_COOKIE, current, options);
    cookieStore.set(ADMIN_USER_COOKIE, cookieStore.get(OSS_USER_COOKIE)?.value ?? '', options);
  }
  cookieStore.set(OSS_TOKEN_COOKIE, token, options);
  cookieStore.set(OSS_USER_COOKIE, JSON.stringify(user), options);
  cookieStore.set(LOGIN_AS_COOKIE, String(user.email ?? user.id), { ...options, httpOnly: false });

  return NextResponse.json({ success: true });
}

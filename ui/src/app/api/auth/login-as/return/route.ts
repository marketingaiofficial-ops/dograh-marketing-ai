// YourVoiceOS (fork, add-only): end "Log in as" and restore the admin's own
// session. Without a saved admin session it simply signs out.

import { cookies } from 'next/headers';
import { NextRequest, NextResponse } from 'next/server';

import { OSS_TOKEN_COOKIE, OSS_USER_COOKIE, sessionCookieOptions } from '@/lib/auth/cookies';
import { ADMIN_TOKEN_COOKIE, ADMIN_USER_COOKIE, LOGIN_AS_COOKIE } from '@/lib/auth/loginAsCookies';

const SESSION_MAX_AGE = 60 * 60 * 24 * 30;

export async function POST(request: NextRequest) {
  const cookieStore = await cookies();
  const adminToken = cookieStore.get(ADMIN_TOKEN_COOKIE)?.value;
  const adminUser = cookieStore.get(ADMIN_USER_COOKIE)?.value;
  const clear = sessionCookieOptions(request, 0);

  if (adminToken) {
    const options = sessionCookieOptions(request, SESSION_MAX_AGE);
    cookieStore.set(OSS_TOKEN_COOKIE, adminToken, options);
    cookieStore.set(OSS_USER_COOKIE, adminUser ?? '', options);
  } else {
    cookieStore.set(OSS_TOKEN_COOKIE, '', clear);
    cookieStore.set(OSS_USER_COOKIE, '', clear);
  }
  cookieStore.set(ADMIN_TOKEN_COOKIE, '', clear);
  cookieStore.set(ADMIN_USER_COOKIE, '', clear);
  cookieStore.set(LOGIN_AS_COOKIE, '', { ...clear, httpOnly: false });

  return NextResponse.json({ success: true, restored: Boolean(adminToken) });
}

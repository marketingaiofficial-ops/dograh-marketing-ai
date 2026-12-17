import { cookies } from 'next/headers';
import { NextRequest, NextResponse } from 'next/server';

import { OSS_TOKEN_COOKIE, OSS_USER_COOKIE, sessionCookieOptions } from '@/lib/auth/cookies';
import { ADMIN_TOKEN_COOKIE, ADMIN_USER_COOKIE, LOGIN_AS_COOKIE } from '@/lib/auth/loginAsCookies';

export async function POST(request: NextRequest) {
  const cookieStore = await cookies();
  const options = sessionCookieOptions(request, 0);

  cookieStore.set(OSS_TOKEN_COOKIE, '', options);
  cookieStore.set(OSS_USER_COOKIE, '', options);
  // YourVoiceOS: also end any admin "Log in as" session.
  cookieStore.set(ADMIN_TOKEN_COOKIE, '', options);
  cookieStore.set(ADMIN_USER_COOKIE, '', options);
  cookieStore.set(LOGIN_AS_COOKIE, '', { ...options, httpOnly: false });

  return NextResponse.json({ success: true });
}

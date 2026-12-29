// YourVoiceOS (fork, add-only): when the server no longer accepts this session
// (the person was blocked, their password changed, or the session ran out),
// an open tab goes to the sign-in page instead of showing failing pages.

import type { Client } from '@/client/client';

import { ADMIN_LOGIN_AS_ENDED_PATH, LOGIN_AS_COOKIE } from './loginAsCookies';

const watched = new WeakSet<Client>();
let checking = false;

/** Asks the server about the session itself: a 401 can also be about something else. */
async function sessionRefused(refused: Request): Promise<boolean> {
    const authorization = refused.headers.get('Authorization');
    // Headers are trimmed, so an empty token leaves just the word.
    if (!authorization || authorization.trim() === 'Bearer') return false;
    const url = new URL('/api/v1/user/access', refused.url);
    const answer = await fetch(url, { headers: { Authorization: authorization } });
    return answer.status === 401;
}

async function leave(): Promise<void> {
    // An admin's "Log in as" ran out: back to their own account.
    const asSomeone = document.cookie.split('; ').some((c) => c.startsWith(`${LOGIN_AS_COOKIE}=`) && c.length > LOGIN_AS_COOKIE.length + 1);
    const ended = await fetch(asSomeone ? '/api/auth/login-as/return' : '/api/auth/logout', { method: 'POST' });
    // Still signed in here: the sign-in page would send them straight back.
    if (!ended.ok) return;
    window.location.replace(asSomeone ? ADMIN_LOGIN_AS_ENDED_PATH : '/auth/login');
}

export function watchForEndedSession(client: Client): void {
    if (watched.has(client)) return;
    watched.add(client);
    client.interceptors.response.use((response, request) => {
        if (response.status === 401 && !checking) {
            checking = true;
            void sessionRefused(request)
                .then((refused) => (refused ? leave() : undefined))
                .catch(() => undefined)
                .finally(() => {
                    checking = false;
                });
        }
        return response;
    });
}

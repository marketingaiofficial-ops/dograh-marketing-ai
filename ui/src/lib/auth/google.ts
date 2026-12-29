// YourVoiceOS (fork, add-only): sign in with Google, on our address and on
// white-label customers' addresses. The steps are explained in
// api/services/yvos/google_sign_in.py. This browser's own secret stays in
// session storage of the address where the person started.

import {
    googleCompleteApiV1PublicYvosGoogleCompletePost,
    googleFinishApiV1PublicYvosGoogleFinishPost,
    googleLinkApiV1PublicYvosGoogleLinkPost,
    googleStartApiV1PublicYvosGoogleStartPost,
} from '@/client/sdk.gen';
import type { GoogleSessionOut } from '@/client/types.gen';
import { detailFromError } from '@/lib/apiError';

const SECRET_KEY = 'yvos_google_secret';
const FAILED = 'Google sign-in did not work. Please try again.';

const hex = (bytes: Uint8Array) => Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');

function unwrap<T>(res: { data?: T; error?: unknown }): T {
    if (res.error || !res.data) throw new Error(detailFromError(res.error, FAILED));
    return res.data;
}

function secret(): string {
    const saved = sessionStorage.getItem(SECRET_KEY);
    if (!saved) throw new Error('Please start the Google sign-in again in this browser tab.');
    return saved;
}

/** Leaves for Google. */
export async function startGoogle(): Promise<void> {
    const verifier = hex(crypto.getRandomValues(new Uint8Array(32)));
    const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier));
    sessionStorage.setItem(SECRET_KEY, verifier);
    const next = unwrap(await googleStartApiV1PublicYvosGoogleStartPost({
        body: { host: window.location.hostname, challenge: hex(new Uint8Array(digest)) },
    }));
    window.location.assign(next.url);
}

/** Google's answer, always on our address: back to where the person started. */
export async function finishGoogle(state: string, idToken: string | null): Promise<void> {
    const next = unwrap(await googleFinishApiV1PublicYvosGoogleFinishPost({ body: { state, id_token: idToken } }));
    window.location.replace(next.url);
}

async function open(session: GoogleSessionOut): Promise<void> {
    const saved = await fetch('/api/auth/session', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: session.token, user: session.user }),
    });
    if (!saved.ok) throw new Error(FAILED);
    sessionStorage.removeItem(SECRET_KEY);
    window.location.replace('/after-sign-in');
}

/** Signs in, or says for which account the password is needed once. */
export async function completeGoogle(ticket: string): Promise<{ email: string; ticket: string } | null> {
    const session = unwrap(await googleCompleteApiV1PublicYvosGoogleCompletePost({ body: { ticket, verifier: secret() } }));
    if (session.password_for && session.ticket) return { email: session.password_for, ticket: session.ticket };
    await open(session);
    return null;
}

export async function linkGoogle(ticket: string, password: string): Promise<void> {
    await open(unwrap(await googleLinkApiV1PublicYvosGoogleLinkPost({ body: { ticket, verifier: secret(), password } })));
}

// YourVoiceOS (fork, add-only): keeps a new sign-in on this address. Says why
// when the account does not belong here.

import { detailFromError } from '@/lib/apiError';

export async function startSession(token: string | null | undefined, user: unknown): Promise<void> {
    const saved = await fetch('/api/auth/session', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token, user }),
    });
    if (!saved.ok) {
        throw new Error(detailFromError(await saved.json().catch(() => null), 'Could not sign you in. Please try again.'));
    }
}

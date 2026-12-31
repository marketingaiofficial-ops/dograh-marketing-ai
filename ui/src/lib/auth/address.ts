// YourVoiceOS (fork, add-only): asks the API whether this person may use the
// platform on the address the page is open on (api/services/yvos/sign_in_address.py).
// Runs on the server. An API that is slow or away never locks anybody out: an
// account opens only its own workspaces on every address anyway.

import type { NextRequest } from 'next/server';

import type { SignInAddressOut } from '@/client/types.gen';
import { getServerBackendUrl } from '@/lib/apiClient';

export async function checkSignInAddress(request: NextRequest, token: string): Promise<SignInAddressOut> {
    try {
        const response = await fetch(`${getServerBackendUrl()}/api/v1/yvos/sign-in-address`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
            body: JSON.stringify({ host: request.headers.get('host') ?? request.nextUrl.host }),
            cache: 'no-store',
            signal: AbortSignal.timeout(15_000),
        });
        if (response.ok) {
            const answer = (await response.json()) as SignInAddressOut;
            if (answer.allowed === false) return answer;
        }
    } catch {
        // Let them in.
    }
    return { allowed: true };
}

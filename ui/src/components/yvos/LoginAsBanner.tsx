'use client';

// YourVoiceOS (fork, add-only): shown on every page while a platform admin
// is logged in as someone else.

import { useEffect, useState } from 'react';

import { returnToAdmin } from '@/lib/auth/loginAs';
import { LOGIN_AS_COOKIE } from '@/lib/auth/loginAsCookies';

function readCookie(name: string): string | null {
    const match = document.cookie.split('; ').find((c) => c.startsWith(`${name}=`));
    return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
}

export function LoginAsBanner() {
    const [who, setWho] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);

    useEffect(() => {
        setWho(readCookie(LOGIN_AS_COOKIE) || null);
    }, []);

    if (!who) return null;
    return (
        <div
            role="status"
            className="sticky top-0 z-[60] flex flex-wrap items-center justify-center gap-3 bg-amber-500 px-4 py-1.5 text-sm font-medium text-black"
        >
            <span>You are logged in as {who} (admin view). Everything you do here happens in their account.</span>
            <button
                type="button"
                disabled={busy}
                onClick={() => {
                    setBusy(true);
                    void returnToAdmin();
                }}
                className="rounded border border-black/40 px-2 py-0.5 text-xs font-semibold hover:bg-black/10"
            >
                {busy ? 'Switching...' : 'Back to my account'}
            </button>
        </div>
    );
}

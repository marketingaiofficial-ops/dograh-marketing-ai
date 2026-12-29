'use client';

// YourVoiceOS (fork, add-only): "Continue with Google" on the sign-in and
// sign-up pages. Shown only once a platform admin has set Google sign-in up.

import { useEffect, useState } from 'react';
import { toast } from 'sonner';

import { googleAvailableApiV1PublicYvosGoogleGet } from '@/client/sdk.gen';
import { Button } from '@/components/ui/button';
import { startGoogle } from '@/lib/auth/google';

function GoogleMark() {
    return (
        <svg viewBox="0 0 48 48" className="h-4 w-4" aria-hidden>
            <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
            <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
            <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
            <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
        </svg>
    );
}

export function GoogleButton() {
    const [available, setAvailable] = useState(false);
    const [busy, setBusy] = useState(false);

    useEffect(() => {
        let active = true;
        googleAvailableApiV1PublicYvosGoogleGet({ query: { host: window.location.hostname } })
            .then((res) => {
                if (active) setAvailable(Boolean(res.data?.available));
            })
            .catch(() => undefined);
        // Back from Google with the browser's Back button: the page is shown as it was left.
        const again = () => setBusy(false);
        window.addEventListener('pageshow', again);
        return () => {
            active = false;
            window.removeEventListener('pageshow', again);
        };
    }, []);

    if (!available) return null;

    const go = async () => {
        setBusy(true);
        try {
            await startGoogle();
        } catch (err) {
            toast.error(err instanceof Error ? err.message : 'Google sign-in did not work. Please try again.');
            setBusy(false);
        }
    };

    return (
        <div className="space-y-4">
            <Button type="button" variant="outline" className="w-full" disabled={busy} onClick={() => void go()}>
                <GoogleMark />
                {busy ? 'Opening Google...' : 'Continue with Google'}
            </Button>
            <div className="flex items-center gap-3 text-xs text-muted-foreground">
                <span className="h-px flex-1 bg-border" />
                or
                <span className="h-px flex-1 bg-border" />
            </div>
        </div>
    );
}

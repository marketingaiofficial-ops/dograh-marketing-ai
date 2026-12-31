'use client';

// YourVoiceOS (fork, add-only): where people come back from Google. Google's
// answer is in the part after "#", which browsers never send to a server.

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';

import { AuthShell } from '@/components/auth/AuthShell';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { completeGoogle, finishGoogle, linkGoogle } from '@/lib/auth/google';

const messageOf = (err: unknown) => (err instanceof Error ? err.message : 'Google sign-in did not work. Please try again.');

export default function GoogleReturnPage() {
    const started = useRef(false);
    const [error, setError] = useState<string | null>(null);
    const [account, setAccount] = useState<{ email: string; ticket: string } | null>(null);
    const [password, setPassword] = useState('');
    const [busy, setBusy] = useState(false);

    useEffect(() => {
        if (started.current) return;
        started.current = true;
        const answer = new URLSearchParams(window.location.hash.slice(1));
        const ticket = new URLSearchParams(window.location.search).get('ticket');
        const state = answer.get('state');
        // Nothing of this stays in the address bar or the history.
        window.history.replaceState(null, '', window.location.pathname);
        const step = state
            ? finishGoogle(state, answer.get('id_token'))
            : ticket
              ? completeGoogle(ticket).then(setAccount)
              : Promise.reject(new Error('Please start the sign-in again.'));
        step.catch((err) => setError(messageOf(err)));
    }, []);

    const link = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!account) return;
        setBusy(true);
        setError(null);
        try {
            await linkGoogle(account.ticket, password);
        } catch (err) {
            setError(messageOf(err));
            setPassword('');
            setBusy(false);
        }
    };

    return (
        <AuthShell>
            {account ? (
                <>
                    <div className="space-y-1.5 text-center">
                        <h1 className="text-2xl font-semibold tracking-tight">Enter your password once</h1>
                        <p className="text-sm text-muted-foreground">
                            {account.email} already has an account here. Enter its password to connect Google. Next time, Google is enough.
                        </p>
                    </div>
                    <form onSubmit={link} className="space-y-4">
                        <div className="space-y-2">
                            <Label htmlFor="password">Password</Label>
                            <Input id="password" type="password" autoComplete="current-password" autoFocus required value={password} onChange={(e) => setPassword(e.target.value)} />
                        </div>
                        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
                        <Button type="submit" className="w-full" disabled={busy}>{busy ? 'Signing in...' : 'Connect Google and sign in'}</Button>
                    </form>
                </>
            ) : (
                <div className="space-y-1.5 text-center">
                    <h1 className="text-2xl font-semibold tracking-tight">{error ? 'Google sign-in stopped' : 'Signing you in...'}</h1>
                    {error && <p role="alert" className="text-sm text-muted-foreground">{error}</p>}
                </div>
            )}
            {(error || account) && (
                <Button asChild variant="outline" className="w-full">
                    <Link href="/auth/login">Back to sign in</Link>
                </Button>
            )}
        </AuthShell>
    );
}

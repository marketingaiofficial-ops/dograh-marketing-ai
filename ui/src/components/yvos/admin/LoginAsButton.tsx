'use client';

// YourVoiceOS (fork, add-only): "Log in as" with a confirmation step.

import { useState } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { loginAsUser } from '@/lib/auth/loginAs';

export function LoginAsButton({ userId, email, opensHere = true }: {
    userId: number;
    email: string | null | undefined;
    /** False on a customer's page when this person last used another workspace. */
    opensHere?: boolean;
}) {
    const [open, setOpen] = useState(false);
    const [busy, setBusy] = useState(false);
    const who = email ?? `user ${userId}`;

    const go = async () => {
        setBusy(true);
        try {
            await loginAsUser(userId);
        } catch (err) {
            toast.error(err instanceof Error ? err.message : 'Could not log in as this user.');
            setBusy(false);
        }
    };

    return (
        <>
            <Button size="sm" variant="outline" onClick={() => setOpen(true)}>Log in as</Button>
            <Dialog open={open} onOpenChange={(v) => !busy && setOpen(v)}>
                <DialogContent>
                    <DialogHeader>
                        <DialogTitle>Log in as {who}?</DialogTitle>
                        <DialogDescription>
                            You will see their account exactly as they do, for up to 2 hours. Anything you change
                            happens in their account. Use &quot;Back to my account&quot; at the top of the page to return.
                            This is recorded in the server log.
                        </DialogDescription>
                    </DialogHeader>
                    {!opensHere && (
                        <p className="rounded-md border border-amber-500/50 bg-amber-500/10 p-3 text-sm">
                            This person last used a different workspace, so that one opens first, not this customer&apos;s.
                            If you change workspace in the menu, it changes for them too.
                        </p>
                    )}
                    <DialogFooter>
                        <Button variant="outline" disabled={busy} onClick={() => setOpen(false)}>Cancel</Button>
                        <Button disabled={busy} onClick={() => void go()}>{busy ? 'Opening...' : `Log in as ${who}`}</Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>
        </>
    );
}

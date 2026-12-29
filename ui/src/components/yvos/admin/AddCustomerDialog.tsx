'use client';

// YourVoiceOS (fork add-on): add a customer, or invite the owner again.

import { type FormEvent, useEffect, useState } from 'react';

import {
    adminAddCustomerApiV1YvosAdminCustomersPost,
    adminInviteOwnerApiV1YvosAdminCustomersOrganizationIdOwnerInvitationPost,
} from '@/client/sdk.gen';
import type { NewCustomerOut } from '@/client/types.gen';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { detailFromError } from '@/lib/apiError';

import { InviteLink } from './InviteLink';

export function AddCustomerDialog({ open, workspace, onClose, onDone }: {
    open: boolean;
    /** An existing workspace whose owner has not joined; leave out for a new customer. */
    workspace?: { id: number; name: string; email?: string | null };
    onClose: () => void;
    onDone: (made: NewCustomerOut) => Promise<void> | void;
}) {
    const [name, setName] = useState('');
    const [email, setEmail] = useState('');
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [made, setMade] = useState<NewCustomerOut | null>(null);
    const suggested = workspace?.email ?? '';

    useEffect(() => {
        if (!open) return;
        setName('');
        setEmail(suggested);
        setError(null);
        setMade(null);
        // Only when it opens: a refresh behind it must not clear the link.
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [open]);

    const submit = async (e: FormEvent) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        try {
            const owner_email = email.trim();
            const res = workspace
                ? await adminInviteOwnerApiV1YvosAdminCustomersOrganizationIdOwnerInvitationPost({
                    path: { organization_id: workspace.id },
                    body: { owner_email },
                })
                : await adminAddCustomerApiV1YvosAdminCustomersPost({ body: { name: name.trim(), owner_email } });
            if (res.error || !res.data) {
                setError(detailFromError(res.error, 'Could not save. Please try again.'));
                return;
            }
            setMade(res.data);
            await onDone(res.data);
        } catch {
            setError('Could not reach the server. Please try again.');
        } finally {
            setBusy(false);
        }
    };

    const title = made
        ? workspace ? 'New link ready' : `${made.name} is added`
        : workspace ? 'Invite the owner' : 'Add customer';

    return (
        <Dialog open={open} onOpenChange={(o) => !o && !busy && onClose()}>
            <DialogContent>
                <DialogHeader>
                    <DialogTitle>{title}</DialogTitle>
                    <DialogDescription>
                        {workspace
                            ? `${workspace.name} has no owner yet. Making a new link stops the old one.`
                            : 'Makes a workspace for a customer. The owner manages its agents, team and wallet.'}
                    </DialogDescription>
                </DialogHeader>
                {made ? (
                    <>
                        {made.invite_url ? (
                            <InviteLink made={made} />
                        ) : (
                            <p className="text-sm">
                                {made.owner_email} already has an account and now owns this workspace. They can switch to it
                                at the top of their dashboard.
                            </p>
                        )}
                        <DialogFooter><Button variant="outline" onClick={onClose}>Done</Button></DialogFooter>
                    </>
                ) : (
                    <form onSubmit={(e) => void submit(e)} className="space-y-4">
                        {!workspace && (
                            <div className="space-y-1">
                                <Label htmlFor="customer-name">Business name</Label>
                                <Input id="customer-name" required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
                            </div>
                        )}
                        <div className="space-y-1">
                            <Label htmlFor="owner-email">Owner&apos;s email</Label>
                            <Input id="owner-email" type="email" required maxLength={254} value={email} onChange={(e) => setEmail(e.target.value)} />
                        </div>
                        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
                        <DialogFooter>
                            <Button type="button" variant="outline" onClick={onClose} disabled={busy}>Cancel</Button>
                            <Button type="submit" disabled={busy || !email.trim() || (!workspace && !name.trim())}>
                                {busy ? 'Saving…' : workspace ? 'Make link' : 'Add customer'}
                            </Button>
                        </DialogFooter>
                    </form>
                )}
            </DialogContent>
        </Dialog>
    );
}

'use client';

// YourVoiceOS (fork add-on): block a person, or give them this admin panel.

import { MoreHorizontal } from 'lucide-react';
import { useState } from 'react';
import { toast } from 'sonner';

import {
    adminBlockUserApiV1YvosAdminUsersUserIdBlockPost,
    adminSetPlatformAdminApiV1YvosAdminUsersUserIdPlatformAdminPut,
    adminUnblockUserApiV1YvosAdminUsersUserIdUnblockPost,
} from '@/client/sdk.gen';
import type { PlatformUserOut } from '@/client/types.gen';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { detailFromError } from '@/lib/apiError';

type Change = 'block' | 'unblock' | 'admin' | 'unadmin';

const TEXT: Record<Change, { menu: string; title: (who: string) => string; body: string; done: string; danger?: boolean }> = {
    block: {
        menu: 'Block user',
        title: (who) => `Block ${who}?`,
        body: 'They are signed out everywhere and cannot sign in again. API keys they made stop working, so anything connected with those keys stops too. Their workspaces, agents and calls stay as they are. To stop calls, suspend the workspace.',
        done: 'Blocked. They cannot sign in any more.',
        danger: true,
    },
    unblock: {
        menu: 'Unblock user',
        title: (who) => `Unblock ${who}?`,
        body: 'They can sign in again with the same password, and their API keys work again.',
        done: 'Unblocked. They can sign in again.',
    },
    admin: {
        menu: 'Make platform admin',
        title: (who) => `Make ${who} a platform admin?`,
        body: 'They can open this admin panel and see and change every customer: wallets, prices, calls, recordings and users. Only do this for people you fully trust.',
        done: 'They are a platform admin now.',
        danger: true,
    },
    unadmin: {
        menu: 'Remove platform admin',
        title: (who) => `Remove ${who} as platform admin?`,
        body: 'They lose this admin panel at once. Their own account and workspaces stay as they are.',
        done: 'They are not a platform admin any more.',
    },
};

function send(change: Change, userId: number, reason: string) {
    const path = { user_id: userId };
    if (change === 'block') return adminBlockUserApiV1YvosAdminUsersUserIdBlockPost({ path, body: { reason } });
    if (change === 'unblock') return adminUnblockUserApiV1YvosAdminUsersUserIdUnblockPost({ path });
    return adminSetPlatformAdminApiV1YvosAdminUsersUserIdPlatformAdminPut({ path, body: { enabled: change === 'admin' } });
}

export function UserAccessMenu({ user, onDone }: { user: PlatformUserOut; onDone: () => Promise<void> | void }) {
    const [change, setChange] = useState<Change | null>(null);
    const [reason, setReason] = useState('');
    const [busy, setBusy] = useState(false);
    const who = user.email ?? `user ${user.id}`;
    const choices: Change[] = user.is_superuser ? ['unadmin'] : user.blocked_at ? ['unblock'] : ['admin', 'block'];
    const text = change && TEXT[change];

    const save = async () => {
        if (!change) return;
        setBusy(true);
        try {
            const res = await send(change, user.id, reason.trim());
            if (res.error) {
                toast.error(detailFromError(res.error, 'Could not save. Please try again.'));
                return;
            }
            toast.success(TEXT[change].done);
            setChange(null);
            await onDone();
        } catch {
            toast.error('Could not reach the server. Please try again.');
        } finally {
            setBusy(false);
        }
    };

    return (
        <>
            <DropdownMenu>
                <DropdownMenuTrigger asChild>
                    <Button size="icon" variant="ghost" className="h-8 w-8" aria-label={`More for ${who}`}>
                        <MoreHorizontal className="h-4 w-4" />
                    </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                    {choices.map((c) => (
                        <DropdownMenuItem
                            key={c}
                            className={c === 'block' ? 'text-destructive' : undefined}
                            onSelect={() => {
                                setReason('');
                                setChange(c);
                            }}
                        >
                            {TEXT[c].menu}
                        </DropdownMenuItem>
                    ))}
                </DropdownMenuContent>
            </DropdownMenu>
            <Dialog open={change !== null} onOpenChange={(o) => !o && !busy && setChange(null)}>
                <DialogContent>
                    <DialogHeader>
                        <DialogTitle className="break-words pr-6">{text?.title(who)}</DialogTitle>
                        <DialogDescription>{text?.body}</DialogDescription>
                    </DialogHeader>
                    {change === 'block' && (
                        <div className="space-y-1">
                            <Label htmlFor="block-reason">Reason (only admins see it)</Label>
                            <Input id="block-reason" value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} />
                        </div>
                    )}
                    <DialogFooter>
                        <Button variant="outline" disabled={busy} onClick={() => setChange(null)}>Cancel</Button>
                        <Button
                            variant={text?.danger ? 'destructive' : 'default'}
                            disabled={busy || (change === 'block' && !reason.trim())}
                            onClick={() => void save()}
                        >
                            {busy ? 'Saving…' : text?.menu}
                        </Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>
        </>
    );
}

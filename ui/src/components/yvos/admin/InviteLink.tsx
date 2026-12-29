'use client';

import { toast } from 'sonner';

import type { NewCustomerOut } from '@/client/types.gen';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { copyTextToClipboard } from '@/lib/clipboard';

/** The one-time link a new owner opens to set a password and join. */
export function InviteLink({ made }: { made: NewCustomerOut }) {
    const url = made.invite_url ?? '';
    const copy = async () => {
        try {
            await copyTextToClipboard(url);
            toast.success('Link copied.');
        } catch {
            toast.error('Could not copy. Select the link and copy it yourself.');
        }
    };
    return (
        <div className="space-y-2">
            <p className="text-sm">
                {made.emailed
                    ? `We emailed the invitation to ${made.owner_email}. You can also send this link yourself:`
                    : `Send this link to ${made.owner_email}. They open it to set a password and join as the owner:`}
            </p>
            <div className="flex gap-2">
                <Input readOnly aria-label="Invitation link" value={url} onFocus={(e) => e.target.select()} className="font-mono text-xs" />
                <Button onClick={() => void copy()}>Copy</Button>
            </div>
            <p className="text-xs text-muted-foreground">
                It works once, until {made.invite_expires_at ? new Date(made.invite_expires_at).toLocaleString() : '7 days from now'}.
                You can make a new link any time on the customer&apos;s page.
            </p>
        </div>
    );
}

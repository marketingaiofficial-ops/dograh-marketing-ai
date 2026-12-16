'use client';

/**
 * YourVoiceOS (fork add-on): permanently erase this workspace's content
 * (agents, calls, recordings, files, keys, credentials). For data-deletion
 * requests under DPDP/GDPR. Owner only; billing records are kept for tax law.
 */

import { useState } from 'react';
import { toast } from 'sonner';

import { eraseWorkspaceApiV1YvosWorkspaceErasePost } from '@/client/sdk.gen';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useAccess } from '@/context/AccessContext';
import { Perm } from '@/lib/access/permissions';
import { detailFromError } from '@/lib/apiError';

export function EraseWorkspaceSection() {
    const { can, access } = useAccess();
    const [typed, setTyped] = useState('');
    const [busy, setBusy] = useState(false);
    const workspaceId = access?.workspace?.id;

    if (!can(Perm.ORG_OWNERSHIP) || !workspaceId) {
        return <p className="text-sm text-muted-foreground">Only the workspace owner can erase its data.</p>;
    }

    const erase = async () => {
        setBusy(true);
        try {
            const res = await eraseWorkspaceApiV1YvosWorkspaceErasePost({
                body: { organization_id: workspaceId, confirmation: typed },
            });
            if (res.error) {
                toast.error(detailFromError(res.error, 'Could not erase the workspace.'));
                return;
            }
            toast.success('Workspace data erased.');
            setTyped('');
            window.location.href = '/';
        } finally {
            setBusy(false);
        }
    };

    return (
        <div className="space-y-3 text-sm">
            <p className="text-muted-foreground">
                Deletes every agent, call, recording, transcript, file, campaign, tool, credential, phone setup and API
                key in <strong className="text-foreground">{access?.workspace?.name}</strong>. This cannot be undone.
                The workspace, its members and billing records (needed for tax) stay. Live calls must finish first.
            </p>
            <div className="flex flex-wrap items-end gap-3">
                <div className="space-y-1">
                    <Label htmlFor="yvos-erase">Type ERASE to confirm</Label>
                    <Input id="yvos-erase" value={typed} onChange={(e) => setTyped(e.target.value)} className="w-40 font-mono" autoComplete="off" />
                </div>
                <Button variant="destructive" disabled={typed !== 'ERASE' || busy} onClick={() => void erase()}>
                    {busy ? 'Erasing…' : 'Erase all data'}
                </Button>
            </div>
        </div>
    );
}

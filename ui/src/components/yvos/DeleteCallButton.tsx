'use client';

/**
 * YourVoiceOS (fork add-on): permanently delete one call, with its recording,
 * transcript and logs. For "delete my data" requests from a caller.
 */

import { Trash2 } from 'lucide-react';
import { useState } from 'react';
import { toast } from 'sonner';

import { deleteCallApiV1YvosCallsWorkflowRunIdDelete } from '@/client/sdk.gen';
import {
    AlertDialog,
    AlertDialogAction,
    AlertDialogCancel,
    AlertDialogContent,
    AlertDialogDescription,
    AlertDialogFooter,
    AlertDialogHeader,
    AlertDialogTitle,
} from '@/components/ui/alert-dialog';
import { Button } from '@/components/ui/button';
import { useAccess } from '@/context/AccessContext';
import { Perm } from '@/lib/access/permissions';
import { detailFromError } from '@/lib/apiError';

export function DeleteCallButton({ runId, returnTo }: { runId: number; returnTo: string }) {
    const { can } = useAccess();
    const [open, setOpen] = useState(false);
    const [busy, setBusy] = useState(false);

    if (!can(Perm.ORG_MANAGE) || !Number.isFinite(runId)) return null;

    const remove = async () => {
        setBusy(true);
        try {
            const res = await deleteCallApiV1YvosCallsWorkflowRunIdDelete({ path: { workflow_run_id: runId } });
            if (res.error) {
                toast.error(detailFromError(res.error, 'Could not delete the call.'));
                return;
            }
            toast.success('Call deleted.');
            setOpen(false);
            window.location.assign(returnTo);
        } finally {
            setBusy(false);
        }
    };

    return (
        <>
            <Button variant="outline" className="gap-2 text-destructive hover:text-destructive" onClick={() => setOpen(true)}>
                <Trash2 className="h-4 w-4" />
                Delete call
            </Button>
            <AlertDialog open={open} onOpenChange={setOpen}>
                <AlertDialogContent>
                    <AlertDialogHeader>
                        <AlertDialogTitle>Delete call #{runId}?</AlertDialogTitle>
                        <AlertDialogDescription>
                            The recording, transcript, logs and collected details are deleted for good. This cannot be undone.
                        </AlertDialogDescription>
                    </AlertDialogHeader>
                    <AlertDialogFooter>
                        <AlertDialogCancel disabled={busy}>Cancel</AlertDialogCancel>
                        <AlertDialogAction
                            disabled={busy}
                            onClick={(e) => {
                                e.preventDefault();
                                void remove();
                            }}
                            className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
                        >
                            {busy ? 'Deleting…' : 'Delete call'}
                        </AlertDialogAction>
                    </AlertDialogFooter>
                </AlertDialogContent>
            </AlertDialog>
        </>
    );
}

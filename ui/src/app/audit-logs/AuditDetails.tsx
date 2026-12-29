'use client';

import { Lock } from 'lucide-react';
import { useEffect, useState } from 'react';

import { getAuditLogApiV1AuditLogsLogIdGet } from '@/client/sdk.gen';
import type { AuditChange, AuditEntry, AuditEntryDetail } from '@/client/types.gen';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Skeleton } from '@/components/ui/skeleton';
import { detailFromError } from '@/lib/apiError';

import { dateParts } from './auditLogs';

/** One entry in full: who, how, from where, and every old and new value. */
export function AuditDetails({ entry, loaded, timezone, onClose }: {
    entry: AuditEntry | null;
    /** The whole entry, when the caller already has it (the admin panel). */
    loaded?: AuditEntryDetail | null;
    timezone: string;
    onClose: () => void;
}) {
    const [fetched, setDetail] = useState<AuditEntryDetail | null>(null);
    const [error, setError] = useState<string | null>(null);
    const detail = loaded ?? fetched;
    const id = loaded ? undefined : entry?.id;

    useEffect(() => {
        setDetail(null);
        setError(null);
        if (id === undefined) return;
        let stale = false;
        void getAuditLogApiV1AuditLogsLogIdGet({ path: { log_id: id } }).then((res) => {
            if (stale) return;
            if (res.error || !res.data) setError(detailFromError(res.error, 'Could not load this entry.'));
            else setDetail(res.data);
        });
        return () => {
            stale = true;
        };
    }, [id]);

    const when = entry && dateParts(entry.created_at, timezone);

    return (
        <Dialog open={entry !== null} onOpenChange={(open) => !open && onClose()}>
            <DialogContent className="flex max-h-[85vh] flex-col sm:max-w-3xl">
                <DialogHeader>
                    <DialogTitle className="break-words pr-6">
                        {entry?.action_label}: {entry?.resource_name || entry?.module_label}
                    </DialogTitle>
                    <DialogDescription>
                        {entry?.module_label} · {when?.date} {when?.time}
                    </DialogDescription>
                </DialogHeader>
                <div className="min-h-0 space-y-5 overflow-y-auto">
                    <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1.5 text-sm">
                        <Row label="Done by" value={entry?.user_email ?? entry?.source_label} />
                        <Row
                            label="Via"
                            value={
                                entry?.api_key_prefix
                                    ? `${entry.source_label} (${entry.api_key_prefix}…)`
                                    : entry?.source_label
                            }
                        />
                        <Row label="ID" value={entry?.resource_id} />
                        <Row label="IP address" value={detail?.ip_address} />
                        <Row label="Browser or app" value={detail?.user_agent} />
                    </dl>
                    {error ? (
                        <p role="alert" className="text-sm text-destructive">{error}</p>
                    ) : !detail ? (
                        <Skeleton className="h-24" />
                    ) : detail.changes.length === 0 ? (
                        <p className="text-sm text-muted-foreground">No field changes were recorded for this action.</p>
                    ) : (
                        <ul className="space-y-3">
                            {detail.changes.map((change, i) => (
                                <Change key={`${change.field}-${i}`} change={change} />
                            ))}
                        </ul>
                    )}
                </div>
            </DialogContent>
        </Dialog>
    );
}

function Row({ label, value }: { label: string; value?: string | null }) {
    if (!value) return null;
    return (
        <>
            <dt className="text-muted-foreground">{label}</dt>
            <dd className="min-w-0 break-words">{value}</dd>
        </>
    );
}

function Change({ change }: { change: AuditChange }) {
    return (
        <li className="rounded-md border">
            <p className="flex items-center gap-1.5 border-b px-3 py-2 text-sm font-medium">
                {change.field}
                {change.secret && <Lock className="h-3.5 w-3.5 text-muted-foreground" aria-label="Secret value, hidden" />}
            </p>
            <div className="grid gap-px bg-border sm:grid-cols-2">
                <Side label="Before" value={change.before} />
                <Side label="After" value={change.after} />
            </div>
        </li>
    );
}

function Side({ label, value }: { label: string; value?: string | null }) {
    return (
        <div className="min-w-0 bg-background px-3 py-2">
            <p className="text-xs text-muted-foreground">{label}</p>
            <p className="mt-0.5 whitespace-pre-wrap break-words text-sm">
                {value ?? <span className="text-muted-foreground">Empty</span>}
            </p>
        </div>
    );
}

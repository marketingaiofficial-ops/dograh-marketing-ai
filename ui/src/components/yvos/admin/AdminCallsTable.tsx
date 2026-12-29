'use client';

// YourVoiceOS (fork, add-only): calls of any workspace, for platform admins.

import Link from 'next/link';

import type { PlatformCallOut } from '@/client/types.gen';
import { MediaPreviewButton, MediaPreviewDialog } from '@/components/MediaPreviewDialog';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { callTypeLabel, minutesFromSeconds, rupees } from '@/components/yvos/format';
import { formatDateTime } from '@/lib/dateTime';

export function AdminCallsTable({ calls, showCustomer = true, empty = 'No calls yet.' }: {
    calls: PlatformCallOut[];
    showCustomer?: boolean;
    empty?: string;
}) {
    const media = MediaPreviewDialog();

    return (
        <>
            <Table>
                <TableHeader>
                    <TableRow>
                        <TableHead>When</TableHead>
                        {showCustomer && <TableHead>Customer</TableHead>}
                        <TableHead>Agent</TableHead>
                        <TableHead>Type</TableHead>
                        <TableHead className="text-right">Length</TableHead>
                        <TableHead className="text-right">Charged</TableHead>
                        <TableHead>Outcome</TableHead>
                        <TableHead className="text-right">Recording</TableHead>
                    </TableRow>
                </TableHeader>
                <TableBody>
                    {calls.map((c) => (
                        <TableRow key={c.id}>
                            <TableCell className="whitespace-nowrap text-sm">
                                {c.created_at ? formatDateTime(c.created_at) : '-'}
                                <div className="text-xs text-muted-foreground">#{c.id}</div>
                            </TableCell>
                            {showCustomer && (
                                <TableCell className="text-sm">
                                    {c.organization_id == null ? '-' : (
                                        <Link className="font-medium hover:underline" href={`/admin/customers/${c.organization_id}`}>
                                            {c.organization_name || `Workspace ${c.organization_id}`}
                                        </Link>
                                    )}
                                </TableCell>
                            )}
                            <TableCell className="text-sm">{c.agent ?? `Agent ${c.workflow_id}`}</TableCell>
                            <TableCell className="whitespace-nowrap text-sm">
                                {callTypeLabel(c.mode, c.call_type)}
                                {c.phone_number && <div className="text-xs text-muted-foreground">{c.phone_number}</div>}
                            </TableCell>
                            <TableCell className="whitespace-nowrap text-right text-sm">
                                {c.is_completed ? minutesFromSeconds(Math.round(c.seconds ?? 0)) : <span className="text-muted-foreground">Not finished</span>}
                            </TableCell>
                            <TableCell className="text-right text-sm">{c.charged_paise == null ? '-' : rupees(c.charged_paise)}</TableCell>
                            <TableCell className="text-sm">{c.outcome || '-'}</TableCell>
                            <TableCell className="text-right">
                                <MediaPreviewButton
                                    recordingUrl={c.recording_url}
                                    transcriptUrl={c.transcript_url}
                                    runId={c.id}
                                    onOpenPreview={media.openPreview}
                                />
                            </TableCell>
                        </TableRow>
                    ))}
                    {calls.length === 0 && (
                        <TableRow>
                            <TableCell colSpan={showCustomer ? 8 : 7} className="text-center text-sm text-muted-foreground">{empty}</TableCell>
                        </TableRow>
                    )}
                </TableBody>
            </Table>
            {media.dialog}
        </>
    );
}

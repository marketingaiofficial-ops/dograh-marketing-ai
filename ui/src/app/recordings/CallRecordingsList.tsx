"use client";

import { Download, ExternalLink, Loader2, PhoneCall, Play, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { getUsageHistoryApiV1OrganizationsUsageRunsGet } from "@/client/sdk.gen";
import type { WorkflowRunUsageResponse } from "@/client/types.gen";
import { CallTypeCell } from "@/components/CallTypeCell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useOrganizationTimezone } from "@/hooks/useOrganizationTimezone";
import { detailFromError } from "@/lib/apiError";
import { useAuth } from "@/lib/auth";
import { formatDateTime } from "@/lib/dateTime";
import { downloadFile, getSignedUrl } from "@/lib/files";

const PAGE_SIZE = 25;

export function formatCallDuration(seconds: number | null | undefined) {
    const total = Math.max(0, Math.round(seconds ?? 0));
    const minutes = Math.floor(total / 60);
    const rest = total % 60;
    if (minutes === 0) return `${rest}s`;
    if (rest === 0) return `${minutes}m`;
    return `${minutes}m ${rest}s`;
}

function callNumber(run: WorkflowRunUsageResponse) {
    return (run.call_type === "inbound" ? run.caller_number : run.called_number) || null;
}

/**
 * Lists every call of the organization, newest first, with its recording.
 * Read-only: uses the same endpoint and storage signing as the Call logs page.
 */
export default function CallRecordingsList() {
    const { user, loading: authLoading } = useAuth();
    const timezone = useOrganizationTimezone();
    const [runs, setRuns] = useState<WorkflowRunUsageResponse[]>([]);
    const [total, setTotal] = useState(0);
    const [page, setPage] = useState(1);
    const [totalPages, setTotalPages] = useState(1);
    const [refresh, setRefresh] = useState(0);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [playing, setPlaying] = useState<{ id: number; url: string } | null>(null);
    const [playLoading, setPlayLoading] = useState<number | null>(null);
    const audioRef = useRef<HTMLAudioElement | null>(null);

    const stopPlayback = useCallback(() => {
        audioRef.current?.pause();
        setPlaying(null);
        setPlayLoading(null);
    }, []);

    useEffect(() => {
        if (authLoading || !user) return;
        let cancelled = false;
        stopPlayback();
        setLoading(true);
        setError(null);
        (async () => {
            try {
                const result = await getUsageHistoryApiV1OrganizationsUsageRunsGet({
                    query: { page, limit: PAGE_SIZE, sort_order: "desc" },
                });
                if (cancelled) return;
                if (result.error || !result.data) {
                    setError(detailFromError(result.error, "Could not load call recordings."));
                    setRuns([]);
                    return;
                }
                setRuns(result.data.runs);
                setTotal(result.data.total_count);
                setTotalPages(Math.max(1, result.data.total_pages));
            } catch {
                if (!cancelled) setError("Could not load call recordings.");
            } finally {
                if (!cancelled) setLoading(false);
            }
        })();
        return () => { cancelled = true; };
    }, [authLoading, user, page, refresh, stopPlayback]);

    const handlePlay = async (run: WorkflowRunUsageResponse) => {
        if (!run.recording_url) return;
        stopPlayback();
        setPlayLoading(run.id);
        try {
            const url = await getSignedUrl(run.recording_url);
            if (!url) {
                toast.error("Could not load this recording.");
                return;
            }
            setPlaying({ id: run.id, url });
        } finally {
            setPlayLoading(null);
        }
    };

    return (
        <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="text-sm text-muted-foreground">
                    {loading ? "Loading calls…" : `${total} call${total === 1 ? "" : "s"}, newest first`}
                </p>
                <Button variant="outline" size="sm" aria-label="Refresh call recordings" disabled={loading}
                    onClick={() => setRefresh((value) => value + 1)}>
                    <RefreshCw className={`mr-2 h-4 w-4 ${loading ? "animate-spin" : ""}`} />Refresh
                </Button>
            </div>
            {error ? <div role="alert" className="rounded-lg border border-destructive/20 bg-destructive/10 p-4 text-destructive">{error}</div>
                : loading ? <Skeleton className="h-40 w-full" />
                    : runs.length === 0 ? <div className="py-12 text-center text-muted-foreground">
                        <PhoneCall className="mx-auto mb-3 h-10 w-10" />
                        <p>No calls yet.</p>
                        <p className="mt-1 text-sm">Every call your agents make or receive will appear here with its recording.</p>
                    </div>
                        : <>
                            <div className="space-y-3">
                                {runs.map((run) => {
                                    const number = callNumber(run);
                                    return (
                                        <div key={run.id} className="rounded-lg border p-4" data-testid={`call-recording-${run.id}`}>
                                            <div className="flex flex-wrap items-start justify-between gap-3">
                                                <div className="min-w-0 flex-1">
                                                    <div className="flex flex-wrap items-center gap-2">
                                                        <span className="font-medium">{run.workflow_name || "Unknown agent"}</span>
                                                        <span className="font-mono text-xs text-muted-foreground">#{run.id}</span>
                                                        <CallTypeCell mode={run.mode} callType={run.call_type} />
                                                        {run.disposition && <Badge variant="secondary">{run.disposition}</Badge>}
                                                    </div>
                                                    <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
                                                        {number && <span>{number}</span>}
                                                        <span>{formatDateTime(run.created_at, timezone)}</span>
                                                        <span>{formatCallDuration(run.call_duration_seconds)}</span>
                                                    </div>
                                                </div>
                                                <div className="flex flex-wrap gap-2">
                                                    {run.recording_url ? <>
                                                        <Button variant="outline" size="sm" disabled={playLoading === run.id}
                                                            aria-label={`Play recording of call ${run.id}`} onClick={() => handlePlay(run)}>
                                                            {playLoading === run.id ? <Loader2 className="mr-2 h-4 w-4 animate-spin" /> : <Play className="mr-2 h-4 w-4" />}Play
                                                        </Button>
                                                        <Button variant="ghost" size="sm" aria-label={`Download recording of call ${run.id}`}
                                                            onClick={() => downloadFile(run.recording_url ?? null)}>
                                                            <Download className="mr-2 h-4 w-4" />Download
                                                        </Button>
                                                    </> : <span className="self-center text-xs text-muted-foreground">No recording</span>}
                                                    <Button variant="ghost" size="sm" asChild>
                                                        <Link href={`/workflow/${run.workflow_id}/run/${run.id}`} aria-label={`Open call ${run.id}`}>
                                                            <ExternalLink className="mr-2 h-4 w-4" />Details
                                                        </Link>
                                                    </Button>
                                                </div>
                                            </div>
                                            {playing?.id === run.id && <audio ref={audioRef} controls autoPlay src={playing.url}
                                                className="mt-3 w-full" aria-label={`Recording of call ${run.id}`}
                                                onError={() => toast.error("Could not play this recording.")} />}
                                        </div>
                                    );
                                })}
                            </div>
                            <div className="flex items-center justify-between">
                                <span className="text-sm text-muted-foreground">Page {page} of {totalPages}</span>
                                <div className="flex gap-2">
                                    <Button variant="outline" disabled={page <= 1} onClick={() => setPage((value) => Math.max(1, value - 1))}>Previous</Button>
                                    <Button variant="outline" disabled={page >= totalPages} onClick={() => setPage((value) => value + 1)}>Next</Button>
                                </div>
                            </div>
                        </>}
        </div>
    );
}

'use client';

/**
 * YourVoiceOS (fork add-on): the audit log, laid out like GoHighLevel's.
 * Admins see who changed what in the workspace; nothing here can be edited.
 */

import {
    ArrowDownToLine,
    ChevronLeft,
    ChevronRight,
    CircleDot,
    Eye,
    type LucideIcon,
    RefreshCw,
    Search,
    SquarePen,
    SquarePlus,
    Trash2,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { toast } from 'sonner';

import {
    auditLogFiltersApiV1AuditLogsFiltersGet,
    listAuditExportsApiV1AuditLogsExportsGet,
    listAuditLogsApiV1AuditLogsGet,
} from '@/client/sdk.gen';
import type { AuditEntry, AuditExport, AuditFilters, AuditOption, AuditPage } from '@/client/types.gen';
import { PageLayout } from '@/components/layout/PageLayout';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { useAccess } from '@/context/AccessContext';
import { useOrganizationTimezone } from '@/hooks/useOrganizationTimezone';
import { Perm } from '@/lib/access/permissions';
import { detailFromError } from '@/lib/apiError';
import { useAuth } from '@/lib/auth';
import { getLocalTimezone } from '@/lib/dateTime';
import { cn } from '@/lib/utils';

import { AuditDetails } from './AuditDetails';
import { type AuditQuery, avatarClass, dateParts, dayIn, downloadAuditCsv } from './auditLogs';

const PAGE_SIZE = 20;
const ALL = 'all';
const DAYS_SHOWN = 60;

const GOOD = 'text-emerald-600 dark:text-emerald-400';
const CHANGED = 'text-blue-600 dark:text-blue-400';
const REMOVED = 'text-red-600 dark:text-red-400';
const ACTION_STYLE: Record<string, { icon: LucideIcon; className: string }> = {
    created: { icon: SquarePlus, className: GOOD },
    invited: { icon: SquarePlus, className: GOOD },
    joined: { icon: SquarePlus, className: GOOD },
    updated: { icon: SquarePen, className: CHANGED },
    deleted: { icon: Trash2, className: REMOVED },
    left: { icon: Trash2, className: REMOVED },
    exported: { icon: ArrowDownToLine, className: CHANGED },
};

export default function AuditLogsPage() {
    const { user, loading: authLoading } = useAuth();
    const { ready: accessReady, can } = useAccess();
    const allowed = can(Perm.ORG_MANAGE);
    const timezone = useOrganizationTimezone() || getLocalTimezone();

    const [tab, setTab] = useState('logs');
    const [search, setSearch] = useState('');
    const [typed, setTyped] = useState('');
    const [person, setPerson] = useState(ALL);
    const [module, setModule] = useState(ALL);
    const [action, setAction] = useState(ALL);
    // Null = the last 60 days, in the workspace's timezone once it is known.
    const [picked, setPicked] = useState<{ start?: string; end?: string }>({});
    const [page, setPage] = useState(1);
    const [reload, setReload] = useState(0);

    const [data, setData] = useState<AuditPage | null>(null);
    const [filters, setFilters] = useState<AuditFilters | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [loading, setLoading] = useState(true);
    const [exporting, setExporting] = useState(false);
    const [open, setOpen] = useState<AuditEntry | null>(null);

    const start = picked.start ?? dayIn(timezone, -DAYS_SHOWN);
    const end = picked.end ?? dayIn(timezone);
    const ready = !authLoading && !!user && accessReady && allowed;

    useEffect(() => {
        const timer = setTimeout(() => {
            setSearch(typed.trim());
            setPage(1);
        }, 300);
        return () => clearTimeout(timer);
    }, [typed]);

    const query: AuditQuery = useMemo(
        () => ({
            start,
            end,
            timezone,
            search: search || undefined,
            user_id: person === ALL ? undefined : Number(person),
            module: module === ALL ? undefined : module,
            action: action === ALL ? undefined : action,
        }),
        [start, end, timezone, search, person, module, action],
    );

    useEffect(() => {
        if (!ready) return;
        let stale = false;
        setLoading(true);
        void listAuditLogsApiV1AuditLogsGet({ query: { ...query, page, page_size: PAGE_SIZE } }).then((res) => {
            if (stale) return;
            if (res.error || !res.data) {
                setError(detailFromError(res.error, 'Could not load the audit log.'));
            } else {
                setError(null);
                setData(res.data);
            }
            setLoading(false);
        });
        return () => {
            stale = true;
        };
    }, [ready, query, page, reload]);

    useEffect(() => {
        if (!ready) return;
        let stale = false;
        void auditLogFiltersApiV1AuditLogsFiltersGet().then((res) => {
            if (!stale && res.data) setFilters(res.data);
        });
        return () => {
            stale = true;
        };
    }, [ready, reload]);

    /** Every filter starts again from the first page. */
    const filterBy = <T,>(set: (value: T) => void) => (value: T) => {
        set(value);
        setPage(1);
    };

    const exportCsv = useCallback(async (wanted: AuditQuery) => {
        setExporting(true);
        try {
            await downloadAuditCsv(wanted);
            setReload((n) => n + 1);
        } catch (e) {
            toast.error(e instanceof Error ? e.message : 'Could not export the audit log.');
        } finally {
            setExporting(false);
        }
    }, []);

    if (accessReady && !allowed) {
        return (
            <PageLayout eyebrow="manage" title="Audit logs">
                <p className="text-sm text-muted-foreground">Only Admins of this workspace can see the audit log.</p>
            </PageLayout>
        );
    }

    const pages = Math.max(1, Math.ceil((data?.total ?? 0) / PAGE_SIZE));

    return (
        <PageLayout
            eyebrow="manage"
            title="Audit logs"
            description="Track all activity, user actions and data changes across your workspace."
            actions={
                <>
                    <Button variant="outline" size="sm" disabled={!ready || exporting} onClick={() => void exportCsv(query)}>
                        <ArrowDownToLine className="mr-1.5 h-4 w-4" />
                        {exporting ? 'Exporting…' : 'Export'}
                    </Button>
                    <Button size="sm" onClick={() => setReload((n) => n + 1)}>
                        <RefreshCw className={cn('mr-1.5 h-4 w-4', loading && 'animate-spin')} />
                        Refresh
                    </Button>
                </>
            }
        >
            <Tabs value={tab} onValueChange={setTab}>
                <TabsList>
                    <TabsTrigger value="logs">Audit logs</TabsTrigger>
                    <TabsTrigger value="exports">Exports</TabsTrigger>
                </TabsList>

                <TabsContent value="logs" className="mt-4 space-y-4">
                    <div className="flex flex-wrap items-center gap-2">
                        <div className="relative w-full sm:w-56">
                            <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
                            <Input
                                aria-label="Search by name or ID"
                                placeholder="Search by name or ID"
                                className="h-9 pl-8"
                                value={typed}
                                onChange={(e) => setTyped(e.target.value)}
                            />
                        </div>
                        <Choice label="User" className="sm:w-[240px]" value={person} onChange={filterBy(setPerson)} options={filters?.users} />
                        <Choice label="Module" value={module} onChange={filterBy(setModule)} options={filters?.modules} />
                        <Choice label="Action" value={action} onChange={filterBy(setAction)} options={filters?.actions} />
                        <div className="flex w-full items-center gap-1.5 sm:w-auto">
                            <Input
                                type="date"
                                aria-label="From"
                                className="h-9 min-w-0 flex-1 px-2 sm:w-[150px] sm:flex-none sm:px-3"
                                value={start}
                                max={end}
                                onChange={(e) => e.target.value && filterBy(setPicked)({ ...picked, start: e.target.value })}
                            />
                            <span className="text-sm text-muted-foreground">to</span>
                            <Input
                                type="date"
                                aria-label="To"
                                className="h-9 min-w-0 flex-1 px-2 sm:w-[150px] sm:flex-none sm:px-3"
                                value={end}
                                min={start}
                                onChange={(e) => e.target.value && filterBy(setPicked)({ ...picked, end: e.target.value })}
                            />
                        </div>
                    </div>

                    {error && (
                        <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/5 px-4 py-3 text-sm text-destructive">
                            {error}
                        </p>
                    )}

                    <div className="overflow-x-auto rounded-md border">
                        <Table>
                            <TableHeader>
                                <TableRow>
                                    <TableHead>Name</TableHead>
                                    <TableHead>Module</TableHead>
                                    <TableHead>Action</TableHead>
                                    <TableHead>Done by</TableHead>
                                    <TableHead>Date &amp; time</TableHead>
                                    <TableHead className="w-12" />
                                </TableRow>
                            </TableHeader>
                            <TableBody className={cn('transition-opacity', loading && data && 'opacity-60')}>
                                {!data && !error &&
                                    Array.from({ length: 6 }, (_, i) => (
                                        <TableRow key={i}>
                                            <TableCell colSpan={6}><Skeleton className="h-8" /></TableCell>
                                        </TableRow>
                                    ))}
                                {data?.items.length === 0 && (
                                    <TableRow>
                                        <TableCell colSpan={6} className="py-12 text-center text-muted-foreground">
                                            No activity matches these filters.
                                        </TableCell>
                                    </TableRow>
                                )}
                                {data?.items.map((entry) => (
                                    <EntryRow key={entry.id} entry={entry} timezone={timezone} onOpen={() => setOpen(entry)} />
                                ))}
                            </TableBody>
                        </Table>
                    </div>

                    {data && data.total > 0 && (
                        <div className="flex items-center justify-between text-sm text-muted-foreground">
                            <span>
                                {data.total.toLocaleString('en-IN')} {data.total === 1 ? 'entry' : 'entries'}
                            </span>
                            <div className="flex items-center gap-2">
                                <Button variant="outline" size="icon" className="h-8 w-8" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                                    <ChevronLeft className="h-4 w-4" />
                                </Button>
                                Page {page} of {pages}
                                <Button variant="outline" size="icon" className="h-8 w-8" aria-label="Next page" disabled={page >= pages} onClick={() => setPage(page + 1)}>
                                    <ChevronRight className="h-4 w-4" />
                                </Button>
                            </div>
                        </div>
                    )}
                </TabsContent>

                <TabsContent value="exports" className="mt-4">
                    {ready && (
                        <Exports
                            timezone={timezone}
                            reload={reload}
                            filters={filters}
                            busy={exporting}
                            onDownload={(wanted) => void exportCsv(wanted)}
                        />
                    )}
                </TabsContent>
            </Tabs>
            <AuditDetails entry={open} timezone={timezone} onClose={() => setOpen(null)} />
        </PageLayout>
    );
}

function Choice({ label, className, value, onChange, options }: {
    label: string;
    className?: string;
    value: string;
    onChange: (value: string) => void;
    options?: AuditOption[];
}) {
    return (
        <Select value={value} onValueChange={onChange}>
            <SelectTrigger className={cn('h-9 w-[170px]', className)} aria-label={label}>
                <SelectValue />
            </SelectTrigger>
            <SelectContent>
                <SelectItem value={ALL}>{label}: All</SelectItem>
                {options?.map((o) => (
                    <SelectItem key={o.value} value={o.value}>{o.label}</SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}

function EntryRow({ entry, timezone, onOpen }: { entry: AuditEntry; timezone: string; onOpen: () => void }) {
    const { icon: Icon, className } = ACTION_STYLE[entry.action] ?? { icon: CircleDot, className: CHANGED };
    const who = entry.user_email ?? entry.source_label;
    const when = dateParts(entry.created_at, timezone);
    return (
        <TableRow>
            <TableCell className="max-w-64">
                <p className="truncate font-medium" title={entry.resource_name ?? undefined}>
                    {entry.resource_name || entry.module_label}
                </p>
                {entry.resource_id && <p className="truncate text-xs text-muted-foreground">{entry.resource_id}</p>}
            </TableCell>
            <TableCell>{entry.module_label}</TableCell>
            <TableCell>
                <span className={cn('inline-flex items-center gap-1.5 font-medium', className)}>
                    <Icon className="h-4 w-4" aria-hidden />
                    {entry.action_label}
                </span>
            </TableCell>
            <TableCell>
                <div className="flex items-center gap-2.5">
                    <span className={cn('flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-medium', avatarClass(who))} aria-hidden>
                        {who.slice(0, 2).toUpperCase()}
                    </span>
                    <div className="min-w-0">
                        <p className="max-w-56 truncate" title={who}>{who}</p>
                        {entry.user_email && <p className="text-xs text-muted-foreground">{entry.source_label}</p>}
                    </div>
                </div>
            </TableCell>
            <TableCell className="whitespace-nowrap">
                <p>{when.date}</p>
                <p className="text-xs text-muted-foreground">{when.time}</p>
            </TableCell>
            <TableCell>
                <Button
                    variant="ghost"
                    size="icon"
                    className="h-8 w-8"
                    aria-label={`View details: ${entry.action_label} ${entry.resource_name ?? entry.module_label}`}
                    onClick={onOpen}
                >
                    <Eye className="h-4 w-4" />
                </Button>
            </TableCell>
        </TableRow>
    );
}

/** Past downloads of the log, each of which can be downloaded again. */
function Exports({ timezone, reload, filters, busy, onDownload }: {
    timezone: string;
    reload: number;
    filters: AuditFilters | null;
    busy: boolean;
    onDownload: (query: AuditQuery) => void;
}) {
    const [items, setItems] = useState<AuditExport[] | null>(null);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        let stale = false;
        void listAuditExportsApiV1AuditLogsExportsGet().then((res) => {
            if (stale) return;
            if (res.error || !res.data) setError(detailFromError(res.error, 'Could not load past exports.'));
            else {
                setError(null);
                setItems(res.data.items);
            }
        });
        return () => {
            stale = true;
        };
    }, [reload]);

    const describe = (used: AuditQuery) => {
        const name = (options: AuditOption[] | undefined, value: unknown) =>
            value ? options?.find((o) => o.value === String(value))?.label ?? String(value) : null;
        const parts = [
            name(filters?.users, used.user_id),
            name(filters?.modules, used.module),
            name(filters?.actions, used.action),
            used.search ? `“${used.search}”` : null,
        ].filter(Boolean);
        return parts.length ? parts.join(', ') : 'Everything';
    };

    if (error) return <p role="alert" className="text-sm text-destructive">{error}</p>;
    if (!items) return <Skeleton className="h-24" />;
    if (items.length === 0) {
        return <p className="py-12 text-center text-sm text-muted-foreground">Nothing has been exported yet.</p>;
    }
    return (
        <div className="overflow-x-auto rounded-md border">
            <Table>
                <TableHeader>
                    <TableRow>
                        <TableHead>Exported</TableHead>
                        <TableHead>By</TableHead>
                        <TableHead>Dates</TableHead>
                        <TableHead>Filters</TableHead>
                        <TableHead>Entries</TableHead>
                        <TableHead className="w-12" />
                    </TableRow>
                </TableHeader>
                <TableBody>
                    {items.map((item) => {
                        const used = item.filters as unknown as AuditQuery;
                        const when = dateParts(item.created_at, timezone);
                        return (
                            <TableRow key={item.id}>
                                <TableCell className="whitespace-nowrap">{when.date} {when.time}</TableCell>
                                <TableCell>{item.user_email}</TableCell>
                                <TableCell className="whitespace-nowrap">{used.start} to {used.end}</TableCell>
                                <TableCell>{describe(used)}</TableCell>
                                <TableCell>{item.rows.toLocaleString('en-IN')}</TableCell>
                                <TableCell>
                                    <Button
                                        variant="ghost"
                                        size="icon"
                                        className="h-8 w-8"
                                        aria-label="Download again"
                                        disabled={busy}
                                        onClick={() => {
                                            // Unset filters are stored as null; leave them out.
                                            const wanted = Object.entries(used).filter(([, v]) => v !== null);
                                            onDownload(Object.fromEntries(wanted) as unknown as AuditQuery);
                                        }}
                                    >
                                        <ArrowDownToLine className="h-4 w-4" />
                                    </Button>
                                </TableCell>
                            </TableRow>
                        );
                    })}
                </TableBody>
            </Table>
        </div>
    );
}

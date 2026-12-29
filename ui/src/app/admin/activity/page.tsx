'use client';

// YourVoiceOS (fork add-on): what everybody did, in every workspace.

import { Eye, RefreshCw } from 'lucide-react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense, useCallback, useEffect, useRef, useState } from 'react';

import { AuditDetails } from '@/app/audit-logs/AuditDetails';
import {
    adminActivityApiV1YvosAdminActivityGet,
    adminActivityFiltersApiV1YvosAdminActivityFiltersGet,
    adminListCustomersApiV1YvosAdminCustomersGet,
} from '@/client/sdk.gen';
import type {
    AdminActivityApiV1YvosAdminActivityGetData,
    AuditOption,
    CustomerOut,
    PlatformActivityEntry,
    PlatformActivityFilters,
} from '@/client/types.gen';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { AdminPage } from '@/components/yvos/admin/AdminShell';
import { Pager } from '@/components/yvos/admin/Pager';
import { detailFromError } from '@/lib/apiError';
import { getLocalTimezone } from '@/lib/dateTime';

const PAGE = 50;
const SELECT = 'h-9 min-w-0 max-w-full rounded-md border border-input bg-background px-3 text-sm';

type Source = NonNullable<NonNullable<AdminActivityApiV1YvosAdminActivityGetData['query']>['source']>;
type Filters = { customer: string; module: string; action: string; source: string; person: string; start: string; end: string };
const NONE: Filters = { customer: '', module: '', action: '', source: '', person: '', start: '', end: '' };

export default function AdminActivityPage() {
    return (
        <Suspense fallback={null}>
            <AdminActivity />
        </Suspense>
    );
}

function AdminActivity() {
    const params = useSearchParams();
    const [filters, setFilters] = useState<Filters>({ ...NONE, customer: params.get('customer') ?? '' });
    const [person, setPerson] = useState('');
    const [offset, setOffset] = useState(0);
    const [options, setOptions] = useState<PlatformActivityFilters | null>(null);
    const [customers, setCustomers] = useState<CustomerOut[]>([]);
    const [entries, setEntries] = useState<PlatformActivityEntry[]>([]);
    const [total, setTotal] = useState(0);
    const [error, setError] = useState<string | null>(null);
    const [loading, setLoading] = useState(true);
    const [open, setOpen] = useState<PlatformActivityEntry | null>(null);
    const latest = useRef(0);

    const load = useCallback(async () => {
        const turn = ++latest.current;
        setLoading(true);
        const res = await adminActivityApiV1YvosAdminActivityGet({
            query: {
                limit: PAGE,
                offset,
                timezone: getLocalTimezone(),
                ...(filters.customer ? { organization_id: Number(filters.customer) } : {}),
                ...(filters.module ? { module: filters.module } : {}),
                ...(filters.action ? { action: filters.action } : {}),
                ...(filters.source ? { source: filters.source as Source } : {}),
                ...(filters.person ? { person: filters.person } : {}),
                ...(filters.start ? { start: filters.start } : {}),
                ...(filters.end ? { end: filters.end } : {}),
            },
        });
        // A slower answer to an older filter must not replace the newer one.
        if (turn !== latest.current) return;
        if (res.error) setError(detailFromError(res.error, 'Could not load the activity.'));
        else {
            setError(null);
            setEntries(res.data?.entries ?? []);
            setTotal(res.data?.total ?? 0);
        }
        setLoading(false);
    }, [offset, filters]);

    useEffect(() => {
        void load();
    }, [load]);

    useEffect(() => {
        void adminActivityFiltersApiV1YvosAdminActivityFiltersGet().then((res) => res.data && setOptions(res.data));
        void adminListCustomersApiV1YvosAdminCustomersGet().then((res) => setCustomers(res.data ?? []));
    }, []);

    const change = (next: Partial<Filters>) => {
        setOffset(0);
        setFilters((f) => ({ ...f, ...next }));
    };
    const filtered = Object.values(filters).some(Boolean);

    return (
        <AdminPage
            title="Activity"
            description="Who changed what, in every workspace. Entries cannot be edited or removed."
            actions={
                <Button variant="outline" size="icon" aria-label="Refresh" onClick={() => void load()}>
                    <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
                </Button>
            }
        >
            <div className="mb-4 flex flex-wrap items-center gap-2">
                <select aria-label="Customer" value={filters.customer} onChange={(e) => change({ customer: e.target.value })} className={SELECT}>
                    <option value="">All customers</option>
                    {customers.map((c) => (
                        <option key={c.organization_id} value={String(c.organization_id)}>
                            {(c.name || `Workspace ${c.organization_id}`) + (c.deleted ? ' (deleted)' : '')}
                        </option>
                    ))}
                </select>
                <Choice label="Area" all="All areas" value={filters.module} options={options?.modules} onChange={(v) => change({ module: v })} />
                <Choice label="Action" all="All actions" value={filters.action} options={options?.actions} onChange={(v) => change({ action: v })} />
                <Choice label="Done from" all="Done from anywhere" value={filters.source} options={options?.sources} onChange={(v) => change({ source: v })} />
                <label className="flex items-center gap-2 text-sm text-muted-foreground">
                    From
                    <Input type="date" className="w-auto" value={filters.start} max={filters.end || undefined} onChange={(e) => change({ start: e.target.value })} />
                </label>
                <label className="flex items-center gap-2 text-sm text-muted-foreground">
                    To
                    <Input type="date" className="w-auto" value={filters.end} min={filters.start || undefined} onChange={(e) => change({ end: e.target.value })} />
                </label>
                <form
                    className="flex w-full gap-2 sm:w-auto"
                    onSubmit={(e) => {
                        e.preventDefault();
                        change({ person: person.trim() });
                    }}
                >
                    <Input placeholder="Done by (email)" aria-label="Done by" value={person} maxLength={200} onChange={(e) => setPerson(e.target.value)} className="sm:w-56" />
                    <Button type="submit" variant="outline">Search</Button>
                </form>
                {filtered && (
                    <Button
                        variant="ghost"
                        onClick={() => {
                            setPerson('');
                            change(NONE);
                        }}
                    >
                        Clear
                    </Button>
                )}
            </div>
            {error && <p role="alert" className="mb-4 text-sm text-destructive">{error}</p>}
            <Card>
                <CardContent className="pt-6">
                    <Table>
                        <TableHeader>
                            <TableRow>
                                <TableHead>When</TableHead>
                                <TableHead>What</TableHead>
                                <TableHead>Customer</TableHead>
                                <TableHead>Done by</TableHead>
                                <TableHead className="w-12" />
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {entries.map((e) => (
                                <TableRow key={e.id}>
                                    <TableCell className="whitespace-nowrap text-sm">{new Date(e.created_at).toLocaleString()}</TableCell>
                                    <TableCell className="max-w-72">
                                        <p className="truncate font-medium" title={e.resource_name ?? undefined}>{e.resource_name || e.module_label}</p>
                                        <p className="text-xs text-muted-foreground">{e.module_label} · {e.action_label}</p>
                                    </TableCell>
                                    <TableCell className="max-w-56 text-sm">
                                        <Link className="block truncate hover:underline" href={`/admin/customers/${e.organization_id}`}>{e.organization_name}</Link>
                                    </TableCell>
                                    <TableCell className="max-w-56 text-sm">
                                        <p className="truncate" title={e.user_email ?? undefined}>{e.user_email ?? 'Unknown'}</p>
                                        <p className="text-xs text-muted-foreground">{e.source_label}</p>
                                    </TableCell>
                                    <TableCell>
                                        <Button
                                            variant="ghost"
                                            size="icon"
                                            className="h-8 w-8"
                                            aria-label={`View details: ${e.action_label} ${e.resource_name ?? e.module_label}`}
                                            onClick={() => setOpen(e)}
                                        >
                                            <Eye className="h-4 w-4" />
                                        </Button>
                                    </TableCell>
                                </TableRow>
                            ))}
                            {entries.length === 0 && !error && (
                                <TableRow>
                                    <TableCell colSpan={5} className="text-center text-sm text-muted-foreground">
                                        {loading ? 'Loading activity…' : filtered ? 'Nothing matches these filters.' : 'No activity yet.'}
                                    </TableCell>
                                </TableRow>
                            )}
                        </TableBody>
                    </Table>
                    <Pager offset={offset} pageSize={PAGE} total={total} onChange={setOffset} />
                </CardContent>
            </Card>
            <AuditDetails entry={open} loaded={open} timezone={getLocalTimezone()} onClose={() => setOpen(null)} />
        </AdminPage>
    );
}

function Choice({ label, all, value, options, onChange }: {
    label: string;
    all: string;
    value: string;
    options?: AuditOption[];
    onChange: (value: string) => void;
}) {
    return (
        <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className={SELECT}>
            <option value="">{all}</option>
            {options?.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
    );
}

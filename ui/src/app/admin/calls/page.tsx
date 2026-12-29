'use client';

// YourVoiceOS (fork add-on): every call and chat on the platform.

import { RefreshCw } from 'lucide-react';
import { useSearchParams } from 'next/navigation';
import { Suspense, useCallback, useEffect, useRef, useState } from 'react';

import { adminCallsApiV1YvosAdminCallsGet, adminListCustomersApiV1YvosAdminCustomersGet } from '@/client/sdk.gen';
import type { CustomerOut, PlatformCallOut } from '@/client/types.gen';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { AdminCallsTable } from '@/components/yvos/admin/AdminCallsTable';
import { AdminPage } from '@/components/yvos/admin/AdminShell';
import { Pager } from '@/components/yvos/admin/Pager';
import { detailFromError } from '@/lib/apiError';
import { getLocalTimezone } from '@/lib/dateTime';

const PAGE = 50;
const SELECT = 'h-9 min-w-0 max-w-full rounded-md border border-input bg-background px-3 text-sm';

type Channel = 'telephony' | 'web' | 'chat';
type Filters = { customer: string; channel: Channel | ''; start: string; end: string; search: string };

export default function AdminCallsPage() {
    return (
        <Suspense fallback={null}>
            <AdminCalls />
        </Suspense>
    );
}

function AdminCalls() {
    const params = useSearchParams();
    const [filters, setFilters] = useState<Filters>({ customer: params.get('customer') ?? '', channel: '', start: '', end: '', search: '' });
    const [search, setSearch] = useState('');
    const [offset, setOffset] = useState(0);
    const [customers, setCustomers] = useState<CustomerOut[]>([]);
    const [calls, setCalls] = useState<PlatformCallOut[]>([]);
    const [total, setTotal] = useState(0);
    const [error, setError] = useState<string | null>(null);
    const [loading, setLoading] = useState(true);
    const latest = useRef(0);

    const load = useCallback(async () => {
        const turn = ++latest.current;
        setLoading(true);
        const res = await adminCallsApiV1YvosAdminCallsGet({
            query: {
                limit: PAGE,
                offset,
                timezone: getLocalTimezone(),
                ...(filters.customer ? { organization_id: Number(filters.customer) } : {}),
                ...(filters.channel ? { channel: filters.channel } : {}),
                ...(filters.search ? { search: filters.search } : {}),
                ...(filters.start ? { start: filters.start } : {}),
                ...(filters.end ? { end: filters.end } : {}),
            },
        });
        // A slower answer to an older filter must not replace the newer one.
        if (turn !== latest.current) return;
        if (res.error) setError(detailFromError(res.error, 'Could not load calls.'));
        else {
            setError(null);
            setCalls(res.data?.calls ?? []);
            setTotal(res.data?.total ?? 0);
        }
        setLoading(false);
    }, [offset, filters]);

    useEffect(() => {
        void load();
    }, [load]);

    useEffect(() => {
        void adminListCustomersApiV1YvosAdminCustomersGet().then((res) => setCustomers(res.data ?? []));
    }, []);

    const change = (part: Partial<Filters>) => {
        setOffset(0);
        setFilters((f) => ({ ...f, ...part }));
    };
    const filtered = Object.values(filters).some(Boolean);

    return (
        <AdminPage
            title="Calls"
            description="Every call and chat of every customer, newest first."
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
                <select aria-label="Type" value={filters.channel} onChange={(e) => change({ channel: e.target.value as Channel | '' })} className={SELECT}>
                    <option value="">All types</option>
                    <option value="telephony">Phone calls</option>
                    <option value="web">Web calls</option>
                    <option value="chat">Text chats</option>
                </select>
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
                        change({ search: search.trim() });
                    }}
                >
                    <Input placeholder="Agent, phone number or call id" aria-label="Search calls" value={search} maxLength={100} onChange={(e) => setSearch(e.target.value)} className="sm:w-64" />
                    <Button type="submit" variant="outline">Search</Button>
                </form>
                {filtered && (
                    <Button
                        variant="ghost"
                        onClick={() => {
                            setSearch('');
                            change({ customer: '', channel: '', start: '', end: '', search: '' });
                        }}
                    >
                        Clear
                    </Button>
                )}
            </div>
            {error && <p className="mb-4 text-sm text-destructive">{error}</p>}
            <Card>
                <CardContent className="pt-6">
                    <AdminCallsTable calls={calls} empty={loading ? 'Loading calls…' : filtered ? 'No calls match these filters.' : 'No calls yet.'} />
                    <Pager offset={offset} pageSize={PAGE} total={total} onChange={setOffset} />
                </CardContent>
            </Card>
        </AdminPage>
    );
}

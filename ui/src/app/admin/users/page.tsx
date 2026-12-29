'use client';

import { useSearchParams } from 'next/navigation';
import { Suspense, useCallback, useEffect, useState } from 'react';

import { adminListCustomersApiV1YvosAdminCustomersGet, adminUsersApiV1YvosAdminUsersGet } from '@/client/sdk.gen';
import type { CustomerOut, PlatformUserOut } from '@/client/types.gen';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { AdminPage } from '@/components/yvos/admin/AdminShell';
import { AdminUsersTable } from '@/components/yvos/admin/AdminUsersTable';
import { Pager } from '@/components/yvos/admin/Pager';
import { roleLabel } from '@/lib/access/permissions';
import { detailFromError } from '@/lib/apiError';

const PAGE = 50;
const ROLES = ['owner', 'admin', 'editor', 'analyst', 'viewer'];

export default function AdminUsersPage() {
    return (
        <Suspense fallback={null}>
            <AdminUsers />
        </Suspense>
    );
}

function AdminUsers() {
    const params = useSearchParams();
    const [customers, setCustomers] = useState<CustomerOut[]>([]);
    const [customer, setCustomer] = useState(params.get('customer') ?? '');
    const [role, setRole] = useState('');
    const [status, setStatus] = useState<'' | 'admins' | 'blocked'>('');
    const [users, setUsers] = useState<PlatformUserOut[]>([]);
    const [total, setTotal] = useState(0);
    const [offset, setOffset] = useState(0);
    const [search, setSearch] = useState('');
    const [query, setQuery] = useState('');
    const [error, setError] = useState<string | null>(null);

    const load = useCallback(async () => {
        const res = await adminUsersApiV1YvosAdminUsersGet({
            query: {
                limit: PAGE,
                offset,
                ...(query ? { search: query } : {}),
                ...(customer ? { organization_id: Number(customer) } : {}),
                ...(role ? { role } : {}),
                ...(status ? { status } : {}),
            },
        });
        if (res.error) setError(detailFromError(res.error, 'Could not load users.'));
        else {
            setError(null);
            setUsers(res.data?.users ?? []);
            setTotal(res.data?.total ?? 0);
        }
    }, [offset, query, customer, role, status]);

    useEffect(() => {
        void load();
    }, [load]);

    useEffect(() => {
        void adminListCustomersApiV1YvosAdminCustomersGet().then((res) => setCustomers((res.data ?? []).filter((c) => !c.deleted || String(c.organization_id) === params.get('customer'))));
    }, [params]);

    const selected = customers.find((c) => String(c.organization_id) === customer);

    return (
        <AdminPage
            title="Users"
            description={selected
                ? `${total} ${total === 1 ? 'person' : 'people'} in ${selected.name || `workspace ${selected.organization_id}`} (owner ${selected.owner_email ?? 'none'}).`
                : status || role || query
                    ? `${total} ${total === 1 ? 'person matches' : 'people match'}.`
                    : `${total} people have an account on the platform.`}
        >
            <div className="mb-3 flex flex-wrap gap-2">
                <select
                    aria-label="Customer"
                    value={customer}
                    onChange={(e) => { setOffset(0); setCustomer(e.target.value); }}
                    className="h-9 max-w-full rounded-md border border-input bg-background px-3 text-sm"
                >
                    <option value="">All customers</option>
                    {customers.map((c) => (
                        <option key={c.organization_id} value={String(c.organization_id)}>
                            {(c.name || `Workspace ${c.organization_id}`) + (c.owner_email ? ` · ${c.owner_email}` : '')}
                        </option>
                    ))}
                </select>
                <select
                    aria-label="Role"
                    value={role}
                    onChange={(e) => { setOffset(0); setRole(e.target.value); }}
                    className="h-9 max-w-full rounded-md border border-input bg-background px-3 text-sm capitalize"
                >
                    <option value="">All roles</option>
                    {ROLES.map((r) => <option key={r} value={r}>{roleLabel(r)}</option>)}
                </select>
                <select
                    aria-label="Show"
                    value={status}
                    onChange={(e) => { setOffset(0); setStatus(e.target.value as typeof status); }}
                    className="h-9 max-w-full rounded-md border border-input bg-background px-3 text-sm"
                >
                    <option value="">Everybody</option>
                    <option value="admins">Platform admins</option>
                    <option value="blocked">Blocked</option>
                </select>
            </div>
            <form
                className="mb-4 flex max-w-md gap-2"
                onSubmit={(e) => {
                    e.preventDefault();
                    setOffset(0);
                    setQuery(search.trim());
                }}
            >
                <Input placeholder="Search by email" value={search} onChange={(e) => setSearch(e.target.value)} />
                <Button type="submit" variant="outline">Search</Button>
            </form>
            {error && <p className="mb-4 text-sm text-destructive">{error}</p>}
            <Card>
                <CardContent className="pt-6">
                    <AdminUsersTable users={users} shows={(id) => !customer || String(id) === customer} empty={!error} onDone={load} />
                    <Pager offset={offset} pageSize={PAGE} total={total} onChange={setOffset} />
                </CardContent>
            </Card>
        </AdminPage>
    );
}

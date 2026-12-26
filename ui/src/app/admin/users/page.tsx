'use client';

import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import { Suspense, useCallback, useEffect, useState } from 'react';

import { adminListCustomersApiV1YvosAdminCustomersGet, adminUsersApiV1YvosAdminUsersGet } from '@/client/sdk.gen';
import type { CustomerOut, PlatformUserOut } from '@/client/types.gen';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { AdminPage } from '@/components/yvos/admin/AdminShell';
import { LoginAsButton } from '@/components/yvos/admin/LoginAsButton';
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
            },
        });
        if (res.error) setError(detailFromError(res.error, 'Could not load users.'));
        else {
            setError(null);
            setUsers(res.data?.users ?? []);
            setTotal(res.data?.total ?? 0);
        }
    }, [offset, query, customer, role]);

    useEffect(() => {
        void load();
    }, [load]);

    useEffect(() => {
        void adminListCustomersApiV1YvosAdminCustomersGet().then((res) => setCustomers(res.data ?? []));
    }, []);

    const selected = customers.find((c) => String(c.organization_id) === customer);


    return (
        <AdminPage
            title="Users"
            description={selected
                ? `${total} ${total === 1 ? 'person' : 'people'} in ${selected.name || `workspace ${selected.organization_id}`} (owner ${selected.owner_email ?? 'none'}).`
                : `${total} people have an account on the platform.`}
        >
            <div className="mb-3 flex flex-wrap gap-2">
                <select
                    aria-label="Customer"
                    value={customer}
                    onChange={(e) => { setOffset(0); setCustomer(e.target.value); }}
                    className="h-9 rounded-md border border-input bg-background px-3 text-sm"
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
                    className="h-9 rounded-md border border-input bg-background px-3 text-sm capitalize"
                >
                    <option value="">All roles</option>
                    {ROLES.map((r) => <option key={r} value={r}>{roleLabel(r)}</option>)}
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
                    <Table>
                        <TableHeader>
                            <TableRow>
                                <TableHead>User</TableHead>
                                <TableHead>Role and account</TableHead>
                                <TableHead>Joined</TableHead>
                                <TableHead className="text-right">Actions</TableHead>
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {users.map((u) => (
                                <TableRow key={u.id}>
                                    <TableCell>
                                        <div className="font-medium">
                                            {u.email ?? `User ${u.id}`}
                                            {u.is_superuser && <Badge className="ml-2">Platform admin</Badge>}
                                        </div>
                                        <div className="text-xs text-muted-foreground">#{u.id}</div>
                                    </TableCell>
                                    <TableCell className="text-sm">
                                        {u.workspaces.length === 0 ? (
                                            <span className="text-muted-foreground">None</span>
                                        ) : (
                                            <div className="flex flex-wrap gap-1">
                                                {u.workspaces.filter((w) => !customer || String(w.organization_id) === customer).map((w) => (
                                                    <Link key={w.organization_id} href={`/admin/customers/${w.organization_id}`}>
                                                        <Badge variant="outline" className="hover:bg-accent">
                                                            <span className="font-semibold">{w.role ? roleLabel(w.role) : 'Member'}</span>{' · '}
                                                            {w.name || `Workspace ${w.organization_id}`}
                                                        </Badge>
                                                    </Link>
                                                ))}
                                            </div>
                                        )}
                                    </TableCell>
                                    <TableCell className="text-sm">{u.created_at ? new Date(u.created_at).toLocaleDateString() : '-'}</TableCell>
                                    <TableCell className="text-right">
                                        {!u.is_superuser && u.email && (
                                            <LoginAsButton userId={u.id} email={u.email} />
                                        )}
                                    </TableCell>
                                </TableRow>
                            ))}
                            {users.length === 0 && !error && (
                                <TableRow><TableCell colSpan={4} className="text-center text-sm text-muted-foreground">No users found.</TableCell></TableRow>
                            )}
                        </TableBody>
                    </Table>
                    <div className="mt-4 flex items-center justify-between text-sm text-muted-foreground">
                        <span>{total === 0 ? '0' : `${offset + 1}–${Math.min(offset + PAGE, total)}`} of {total}</span>
                        <div className="flex gap-2">
                            <Button size="sm" variant="outline" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</Button>
                            <Button size="sm" variant="outline" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>Next</Button>
                        </div>
                    </div>
                </CardContent>
            </Card>
        </AdminPage>
    );
}

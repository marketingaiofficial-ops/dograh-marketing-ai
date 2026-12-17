'use client';

import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';

import { adminUsersApiV1YvosAdminUsersGet } from '@/client/sdk.gen';
import type { PlatformUserOut } from '@/client/types.gen';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { AdminPage } from '@/components/yvos/admin/AdminShell';
import { detailFromError } from '@/lib/apiError';

const PAGE = 50;

export default function AdminUsersPage() {
    const [users, setUsers] = useState<PlatformUserOut[]>([]);
    const [total, setTotal] = useState(0);
    const [offset, setOffset] = useState(0);
    const [search, setSearch] = useState('');
    const [query, setQuery] = useState('');
    const [error, setError] = useState<string | null>(null);

    const load = useCallback(async () => {
        const res = await adminUsersApiV1YvosAdminUsersGet({
            query: { limit: PAGE, offset, ...(query ? { search: query } : {}) },
        });
        if (res.error) setError(detailFromError(res.error, 'Could not load users.'));
        else {
            setError(null);
            setUsers(res.data?.users ?? []);
            setTotal(res.data?.total ?? 0);
        }
    }, [offset, query]);

    useEffect(() => {
        void load();
    }, [load]);

    return (
        <AdminPage title="Users" description={`${total} people have an account on the platform.`}>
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
                                <TableHead>Workspaces</TableHead>
                                <TableHead>Joined</TableHead>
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
                                                {u.workspaces.map((w) => (
                                                    <Link key={w.organization_id} href={`/admin/customers/${w.organization_id}`}>
                                                        <Badge variant="outline" className="hover:bg-accent">
                                                            {w.name || `Workspace ${w.organization_id}`}{w.role ? ` · ${w.role}` : ''}
                                                        </Badge>
                                                    </Link>
                                                ))}
                                            </div>
                                        )}
                                    </TableCell>
                                    <TableCell className="text-sm">{u.created_at ? new Date(u.created_at).toLocaleDateString() : '-'}</TableCell>
                                </TableRow>
                            ))}
                            {users.length === 0 && !error && (
                                <TableRow><TableCell colSpan={3} className="text-center text-sm text-muted-foreground">No users found.</TableCell></TableRow>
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

'use client';

// YourVoiceOS (fork add-on): people in the admin panel, with their roles and
// what an admin can do for them.

import Link from 'next/link';

import type { PlatformUserOut } from '@/client/types.gen';
import { Badge } from '@/components/ui/badge';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { roleLabel } from '@/lib/access/permissions';
import { useAuth } from '@/lib/auth';

import { LoginAsButton } from './LoginAsButton';
import { UserAccessMenu } from './UserAccessMenu';

export function AdminUsersTable({ users, shows, empty, onDone }: {
    users: PlatformUserOut[];
    /** Which of a person's workspaces to name. */
    shows: (organizationId: number) => boolean;
    /** Say so when there is nobody. */
    empty: boolean;
    onDone: () => Promise<void>;
}) {
    const { user: signedIn } = useAuth();
    const me = signedIn ? String(signedIn.id) : null;
    return (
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
                                {u.blocked_at && <Badge variant="destructive" className="ml-2">Blocked</Badge>}
                            </div>
                            <div className="text-xs text-muted-foreground">
                                #{u.id}
                                {u.blocked_at && ` · ${u.blocked_reason} · since ${new Date(u.blocked_at).toLocaleDateString()}`}
                            </div>
                        </TableCell>
                        <TableCell className="text-sm">
                            {u.workspaces.length === 0 ? (
                                <span className="text-muted-foreground">None</span>
                            ) : (
                                <div className="flex flex-wrap gap-1">
                                    {u.workspaces.filter((w) => shows(w.organization_id)).map((w) => (
                                        <Link key={w.organization_id} href={`/admin/customers/${w.organization_id}`}>
                                            <Badge variant="outline" className="whitespace-nowrap hover:bg-accent">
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
                            <div className="flex items-center justify-end gap-1">
                                {!u.is_superuser && u.email && <LoginAsButton userId={u.id} email={u.email} />}
                                {me && me !== String(u.id) && <UserAccessMenu user={u} onDone={onDone} />}
                            </div>
                        </TableCell>
                    </TableRow>
                ))}
                {users.length === 0 && empty && (
                    <TableRow><TableCell colSpan={4} className="text-center text-sm text-muted-foreground">No users found.</TableCell></TableRow>
                )}
            </TableBody>
        </Table>
    );
}

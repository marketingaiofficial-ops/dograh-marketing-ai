'use client';

/** YourVoiceOS (fork add-on): who signed up on a white-label customer's own address. */

import { useEffect, useState } from 'react';

import { brandingSignupsApiV1YvosBrandingSignupsGet } from '@/client/sdk.gen';
import type { BrandAccountOut } from '@/client/types.gen';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';

export function SignupsCard() {
    const [accounts, setAccounts] = useState<BrandAccountOut[] | null>(null);
    useEffect(() => {
        void brandingSignupsApiV1YvosBrandingSignupsGet().then((res) => {
            if (res.data) setAccounts(res.data);
        });
    }, []);
    if (!accounts) return null;
    return (
        <Card>
            <CardHeader>
                <CardTitle>Sign-ups in your brand</CardTitle>
                <CardDescription>People who made an account on your domain. Each has their own separate workspace, so you can see who joined but not open it.</CardDescription>
            </CardHeader>
            <CardContent>
                {accounts.length === 0 ? (
                    <p className="text-sm text-muted-foreground">Nobody has signed up on your domain yet.</p>
                ) : (
                    <Table>
                        <TableHeader>
                            <TableRow><TableHead>Email</TableHead><TableHead>Workspace</TableHead><TableHead>Joined</TableHead></TableRow>
                        </TableHeader>
                        <TableBody>
                            {accounts.map((a) => (
                                <TableRow key={a.organization_id}>
                                    <TableCell className="text-sm">{a.owner_email ?? '-'}</TableCell>
                                    <TableCell className="text-sm">{a.name || `Workspace ${a.organization_id}`}</TableCell>
                                    <TableCell className="text-sm">{a.created_at ? new Date(a.created_at).toLocaleDateString() : '-'}</TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                )}
            </CardContent>
        </Card>
    );
}

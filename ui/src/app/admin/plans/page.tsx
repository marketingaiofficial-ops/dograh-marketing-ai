'use client';

import { useCallback, useEffect, useState } from 'react';

import { adminListPlansApiV1YvosAdminPlansGet } from '@/client/sdk.gen';
import type { PlanOut } from '@/client/types.gen';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { AdminPage } from '@/components/yvos/admin/AdminShell';
import { PlanDialog } from '@/components/yvos/admin/CustomersPanel';
import { perMinute } from '@/components/yvos/format';
import { detailFromError } from '@/lib/apiError';

export default function AdminPlansPage() {
    const [plans, setPlans] = useState<PlanOut[]>([]);
    const [error, setError] = useState<string | null>(null);
    const [edit, setEdit] = useState<PlanOut | 'new' | null>(null);

    const load = useCallback(async () => {
        const res = await adminListPlansApiV1YvosAdminPlansGet();
        if (res.error) setError(detailFromError(res.error, 'Could not load plans.'));
        else {
            setError(null);
            setPlans(res.data ?? []);
        }
    }, []);

    useEffect(() => {
        void load();
    }, [load]);

    return (
        <AdminPage
            title="Plans"
            description="Per-minute prices in rupees (GST added on top). The default plan is used when billing is turned on for a workspace."
            actions={<Button onClick={() => setEdit('new')}>New plan</Button>}
        >
            {error && <p className="mb-4 text-sm text-destructive">{error}</p>}
            <Card>
                <CardContent className="pt-6">
                    <Table>
                        <TableHeader>
                            <TableRow>
                                <TableHead>Name</TableHead>
                                <TableHead>Price</TableHead>
                                <TableHead>Billed per</TableHead>
                                <TableHead>Status</TableHead>
                                <TableHead />
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {plans.map((p) => (
                                <TableRow key={p.id}>
                                    <TableCell>
                                        <div className="font-medium">{p.name}{p.is_default && <Badge className="ml-2">Default</Badge>}</div>
                                        {p.description && <div className="text-xs text-muted-foreground">{p.description}</div>}
                                    </TableCell>
                                    <TableCell>{perMinute(p.price_per_minute_paise)}</TableCell>
                                    <TableCell>{p.billing_increment_seconds} s</TableCell>
                                    <TableCell>{p.is_active ? 'Active' : <Badge variant="secondary">Hidden</Badge>}</TableCell>
                                    <TableCell className="text-right"><Button size="sm" variant="ghost" onClick={() => setEdit(p)}>Edit</Button></TableCell>
                                </TableRow>
                            ))}
                            {plans.length === 0 && !error && (
                                <TableRow><TableCell colSpan={5} className="text-center text-sm text-muted-foreground">No plans yet. Make one before turning billing on.</TableCell></TableRow>
                            )}
                        </TableBody>
                    </Table>
                </CardContent>
            </Card>
            <PlanDialog plan={edit} onClose={() => setEdit(null)} onDone={load} />
        </AdminPage>
    );
}

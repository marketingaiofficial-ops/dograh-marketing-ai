'use client';

import { CheckCircle2, RefreshCw, XCircle } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';

import { adminSystemApiV1YvosAdminSystemGet } from '@/client/sdk.gen';
import type { SystemStatusOut } from '@/client/types.gen';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { AdminPage } from '@/components/yvos/admin/AdminShell';
import { GoogleSignInCard } from '@/components/yvos/admin/GoogleSignInCard';
import { detailFromError } from '@/lib/apiError';

export default function AdminSystemPage() {
    const [data, setData] = useState<SystemStatusOut | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [loading, setLoading] = useState(true);

    const load = useCallback(async () => {
        setLoading(true);
        const res = await adminSystemApiV1YvosAdminSystemGet();
        if (res.error) setError(detailFromError(res.error, 'Could not load system status.'));
        else {
            setError(null);
            setData(res.data ?? null);
        }
        setLoading(false);
    }, []);

    useEffect(() => {
        void load();
    }, [load]);

    const rows = data
        ? [
              ...data.checks,
              {
                  name: 'Online payments (Razorpay)',
                  ok: data.online_payments,
                  detail: data.online_payments ? 'Keys set' : 'Not set up yet: customers cannot top up online',
              },
              {
                  name: 'GST invoice seller details',
                  ok: data.billing_seller_configured,
                  detail: data.billing_seller_configured ? 'Seller GSTIN set' : 'Seller GSTIN not set: invoices cannot be issued',
              },
          ]
        : [];

    return (
        <AdminPage
            title="System"
            description="Health of the platform's own services."
            actions={
                <Button variant="outline" size="icon" aria-label="Refresh" onClick={() => void load()}>
                    <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
                </Button>
            }
        >
            {error && <p className="mb-4 text-sm text-destructive">{error}</p>}
            {data && (
                <Card>
                    <CardHeader>
                        <CardTitle className="text-base">Version {data.version} · {data.deployment_mode}</CardTitle>
                    </CardHeader>
                    <CardContent className="divide-y divide-border/70">
                        {rows.map((c) => (
                            <div key={c.name} className="flex items-start gap-3 py-3">
                                {c.ok ? (
                                    <CheckCircle2 className="mt-0.5 h-4 w-4 text-emerald-600" aria-label="OK" />
                                ) : (
                                    <XCircle className="mt-0.5 h-4 w-4 text-destructive" aria-label="Problem" />
                                )}
                                <div>
                                    <div className="text-sm font-medium">{c.name}</div>
                                    {c.detail && <div className="text-xs text-muted-foreground">{c.detail}</div>}
                                </div>
                            </div>
                        ))}
                    </CardContent>
                </Card>
            )}
            <GoogleSignInCard />
        </AdminPage>
    );
}

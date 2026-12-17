'use client';

/**
 * YourVoiceOS (fork add-on): picks the billing screen. When the INR wallet is
 * switched on for this workspace it shows the wallet; otherwise (wallet off,
 * or the check fails) it shows Dograh's own billing page exactly as before.
 */

import { type ReactNode, useEffect, useRef, useState } from 'react';

import { getBillingAccountApiV1YvosBillingAccountGet } from '@/client/sdk.gen';
import type { BillingAccountOut } from '@/client/types.gen';
import { PageLayout } from '@/components/layout/PageLayout';
import { Skeleton } from '@/components/ui/skeleton';
import { useAuth } from '@/lib/auth';

import { WalletPanel } from './WalletPanel';

export function YvosBillingSwitch({ fallback }: { fallback: ReactNode }) {
    const { user, loading: authLoading } = useAuth();
    const [account, setAccount] = useState<BillingAccountOut | null>(null);
    const [checked, setChecked] = useState(false);
    const hasFetched = useRef(false);

    useEffect(() => {
        if (authLoading || !user || hasFetched.current) return;
        hasFetched.current = true;
        void getBillingAccountApiV1YvosBillingAccountGet()
            .then((res) => setAccount(res.error ? null : (res.data ?? null)))
            .catch(() => setAccount(null))
            .finally(() => setChecked(true));
    }, [authLoading, user]);

    // Signed out: let Dograh's page handle it, as before.
    if (!authLoading && !user) return <>{fallback}</>;

    if (!checked) {
        return (
            <PageLayout eyebrow="manage" title="Billing" description="Balance, usage and invoices for this workspace.">
                <Skeleton className="h-32 w-full" />
            </PageLayout>
        );
    }

    if (!account?.enabled) return <>{fallback}</>;

    return (
        <PageLayout eyebrow="manage" title="Billing" description="Prepaid wallet in rupees. Calls are charged per minute from your balance.">
            <WalletPanel initialAccount={account} />
        </PageLayout>
    );
}

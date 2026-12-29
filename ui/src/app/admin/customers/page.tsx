'use client';

import { useSearchParams } from 'next/navigation';
import { Suspense } from 'react';

import { AdminPage } from '@/components/yvos/admin/AdminShell';
import { CustomersPanel } from '@/components/yvos/admin/CustomersPanel';

export default function AdminCustomersPage() {
    return (
        <AdminPage title="Customers" description="Every workspace: wallet, plan, usage. Open one to see members, calls or to suspend it.">
            <Suspense fallback={null}>
                <Customers />
            </Suspense>
        </AdminPage>
    );
}

function Customers() {
    const show = useSearchParams().get('show');
    return <CustomersPanel showPlans={false} detailHref={(id) => `/admin/customers/${id}`} initialFilter={show} />;
}

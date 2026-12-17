'use client';

import { AdminPage } from '@/components/yvos/admin/AdminShell';
import { CustomersPanel } from '@/components/yvos/admin/CustomersPanel';

export default function AdminCustomersPage() {
    return (
        <AdminPage title="Customers" description="Every workspace: wallet, plan, usage. Open one to see members, calls or to suspend it.">
            <CustomersPanel showPlans={false} detailHref={(id) => `/admin/customers/${id}`} />
        </AdminPage>
    );
}

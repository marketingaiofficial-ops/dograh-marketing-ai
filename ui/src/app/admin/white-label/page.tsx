'use client';

import { AdminPage } from '@/components/yvos/admin/AdminShell';
import { WhiteLabelPanel } from '@/components/yvos/admin/WhiteLabelPanel';

export default function AdminWhiteLabelPage() {
    return (
        <AdminPage title="Whitelabel" description="Customers who use the platform under their own brand: their users, plans and invoices in one place.">
            <WhiteLabelPanel />
        </AdminPage>
    );
}

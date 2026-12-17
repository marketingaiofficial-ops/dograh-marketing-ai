'use client';

import { Suspense } from 'react';

import RunsPage from '@/app/superadmin/runs/page';

// Every call on the platform, with filters, recordings and transcripts.
export default function AdminCallsPage() {
    return (
        <Suspense fallback={<div className="p-8 text-sm text-muted-foreground">Loading calls…</div>}>
            <RunsPage />
        </Suspense>
    );
}

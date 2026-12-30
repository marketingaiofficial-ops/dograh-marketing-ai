'use client';

// YourVoiceOS (fork add-on): does a white-label customer's own domain open the
// dashboard yet? Checks once when shown, and again on a click.

import { useCallback, useEffect, useState } from 'react';

import { adminCheckDomainApiV1YvosAdminCustomersOrganizationIdDomainCheckGet } from '@/client/sdk.gen';

const LABELS = {
    checking: { text: 'Checking…', className: 'text-muted-foreground' },
    connected: { text: 'Connected', className: 'text-emerald-700 dark:text-emerald-400' },
    not_connected: { text: 'Not connected yet', className: 'text-amber-700 dark:text-amber-400' },
    not_found: { text: 'No DNS record yet', className: 'text-amber-700 dark:text-amber-400' },
    failed: { text: 'Could not check', className: 'text-destructive' },
} as const;

export function DomainStatus({ organizationId, domain }: { organizationId: number; domain: string }) {
    const [status, setStatus] = useState<keyof typeof LABELS>('checking');

    const check = useCallback(async () => {
        setStatus('checking');
        try {
            const res = await adminCheckDomainApiV1YvosAdminCustomersOrganizationIdDomainCheckGet({
                path: { organization_id: organizationId },
            });
            setStatus(res.data?.status ?? 'failed');
        } catch {
            setStatus('failed');
        }
    }, [organizationId]);

    // Another domain needs a new check.
    useEffect(() => {
        void check();
    }, [check, domain]);

    return (
        <span className="inline-flex flex-wrap items-center gap-x-2 text-xs">
            <span className={LABELS[status].className}>{LABELS[status].text}</span>
            {status !== 'checking' && (
                <button type="button" className="text-primary underline-offset-4 hover:underline" aria-label={`Check ${domain} again`} onClick={() => void check()}>
                    Check again
                </button>
            )}
        </span>
    );
}

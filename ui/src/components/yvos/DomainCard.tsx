'use client';

/** YourVoiceOS (fork add-on): how a workspace connects its own domain. */

import { CheckCircle2, CircleAlert, Copy } from 'lucide-react';
import { useEffect, useState } from 'react';
import { toast } from 'sonner';

import { checkBrandingDomainApiV1YvosBrandingDomainCheckGet } from '@/client/sdk.gen';
import type { DomainCheckOut } from '@/client/types.gen';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { detailFromError } from '@/lib/apiError';

import { dashboardHost, isOurSubdomain } from './ourDomain';

const RESULTS: Record<DomainCheckOut['status'], string> = {
    connected: 'Connected. Your domain opens your dashboard.',
    not_connected: 'The domain exists but does not open your dashboard yet. Check the record. If it is right, we still have to connect it on our side.',
    not_found: 'We cannot find this domain yet. Check the record. A new one can take up to a day to show.',
};

export function DomainCard({ domain }: { domain: string }) {
    const [checking, setChecking] = useState(false);
    const [check, setCheck] = useState<DomainCheckOut | null>(null);
    const [host, setHost] = useState('');

    useEffect(() => {
        setHost(dashboardHost());
        setCheck(null);
    }, [domain]);

    const run = async () => {
        setChecking(true);
        const res = await checkBrandingDomainApiV1YvosBrandingDomainCheckGet();
        setChecking(false);
        if (res.error || !res.data) toast.error(detailFromError(res.error, 'Could not check the domain.'));
        else setCheck(res.data);
    };

    const copy = async () => {
        try {
            await navigator.clipboard.writeText(host);
            toast.success('Copied.');
        } catch {
            toast.error('Could not copy. Select the text and copy it.');
        }
    };

    return (
        <Card>
            <CardHeader>
                <CardTitle>Connect your domain</CardTitle>
                <CardDescription>Until this is done, your team uses the normal address and sees your brand after signing in.</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4 text-sm">
                {isOurSubdomain(domain, host) ? (
                    <p>This address is on our own domain, so you have no record to add. We connect it for you. Then press Check domain.</p>
                ) : (
                    <ol className="list-decimal space-y-3 pl-5">
                        <li>
                            Add this record where you manage your domain:
                            <dl className="mt-2 grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-4 gap-y-1 rounded-md border p-3 font-mono text-xs">
                                <dt className="text-muted-foreground">Type</dt><dd>CNAME</dd>
                                <dt className="text-muted-foreground">Name</dt><dd className="break-all">{domain}</dd>
                                <dt className="text-muted-foreground">Value</dt>
                                <dd className="flex items-center gap-1 break-all">
                                    {host}
                                    <Button variant="ghost" size="icon" className="h-6 w-6" aria-label="Copy the value" onClick={() => void copy()}><Copy className="h-3 w-3" /></Button>
                                </dd>
                            </dl>
                            <p className="mt-2 text-muted-foreground">
                                Some sites, such as Hostinger, want only the first part as the name: <span className="font-mono text-foreground">{domain.split('.')[0]}</span>
                            </p>
                        </li>
                        <li>Tell us the domain. We connect it on our side.</li>
                        <li>Press Check domain.</li>
                    </ol>
                )}
                <div className="flex flex-wrap items-center gap-3">
                    <Button variant="outline" onClick={() => void run()} disabled={checking}>{checking ? 'Checking…' : 'Check domain'}</Button>
                    {check && (
                        <p role="status" className="flex items-center gap-2">
                            {check.status === 'connected' ? <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" /> : <CircleAlert className="h-4 w-4 shrink-0 text-amber-600" />}
                            {RESULTS[check.status]}
                        </p>
                    )}
                </div>
            </CardContent>
        </Card>
    );
}

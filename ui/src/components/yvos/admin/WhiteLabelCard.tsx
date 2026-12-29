'use client';

/**
 * YourVoiceOS (fork add-on): white label of one customer, for the platform
 * admin: give it or take it back, and see what the customer set. The customer
 * fills in the brand themselves, on the White label page in their own menu.
 */

import { useEffect, useState } from 'react';

import type { WorkspaceDetailOut } from '@/client/types.gen';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';

import { dashboardHost, isOurSubdomain } from '../ourDomain';
import { DomainStatus } from './DomainStatus';
import { WhiteLabelButton } from './WhiteLabelButton';

export function WhiteLabelCard({ detail, name, onToggle }: {
    detail: WorkspaceDetailOut;
    name: string;
    onToggle: (enabled: boolean) => Promise<void>;
}) {
    const b = detail.branding;
    const hasBrand = !!(b.brand_name || b.logo_url || b.custom_domain || b.support_email);
    const [host, setHost] = useState('');
    useEffect(() => setHost(dashboardHost()), []);
    const ours = !!b.custom_domain && isOurSubdomain(b.custom_domain, host);
    return (
        <Card>
            <CardHeader className="flex flex-col items-start justify-between gap-4 space-y-0 sm:flex-row">
                <div>
                    <CardTitle>White label</CardTitle>
                    <CardDescription>
                        Give it to this customer and a White label page appears in their own menu. There they set their name, logo,
                        colour, links and domain. Removing it hides their brand but keeps what they saved.
                    </CardDescription>
                </div>
                <WhiteLabelButton name={name} on={!!b.white_label_enabled} disabled={detail.deleted} onChange={(on) => void onToggle(on)} />
            </CardHeader>
            {hasBrand && (
                <CardContent className="space-y-3 text-sm">
                    <div className="flex flex-wrap items-center gap-3">
                        {b.logo_url && (
                            // eslint-disable-next-line @next/next/no-img-element
                            <img src={b.logo_url} alt="" className="h-8 max-w-32 rounded object-contain ring-1 ring-border" />
                        )}
                        <span style={b.primary_color ? { color: b.primary_color } : undefined} className="font-medium">{b.brand_name || 'No brand name'}</span>
                        {b.custom_domain && <span className="break-all font-mono text-muted-foreground">{b.custom_domain}</span>}
                        {b.support_email && <span className="break-all text-muted-foreground">{b.support_email}</span>}
                    </div>
                    {b.white_label_enabled && b.custom_domain && (
                        <DomainStatus organizationId={detail.organization_id} domain={b.custom_domain} />
                    )}
                    {b.white_label_enabled && b.custom_domain && (
                        <p className="text-muted-foreground">
                            {ours ? (
                                <>
                                    Your part for this free address: in Cloudflare, open the tunnel that already runs your own address (not a new one), then Routes, Add route, Published application. Add{' '}
                                    <span className="break-all font-mono text-foreground">{b.custom_domain}</span> with the service URL{' '}
                                    <span className="font-mono text-foreground">http://ui:3010</span>. The customer has nothing to add.
                                </>
                            ) : (
                                <>
                                    Your part for their domain: in your Cloudflare account, open your site, then SSL/TLS, then Custom Hostnames, and add{' '}
                                    <span className="break-all font-mono text-foreground">{b.custom_domain}</span>. Your tunnel must also accept this domain.
                                </>
                            )}
                        </p>
                    )}
                </CardContent>
            )}
        </Card>
    );
}

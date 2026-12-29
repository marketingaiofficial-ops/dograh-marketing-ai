'use client';

/**
 * YourVoiceOS (fork add-on): everything about one customer's white-label in
 * one place: the on/off switch, their brand, and their own domain.
 */

import { CheckCircle2, CircleAlert, Copy } from 'lucide-react';
import { useEffect, useState } from 'react';
import { toast } from 'sonner';

import {
    adminCheckDomainApiV1YvosAdminCustomersOrganizationIdBrandingDomainCheckGet,
    adminPutBrandingApiV1YvosAdminCustomersOrganizationIdBrandingPut,
} from '@/client/sdk.gen';
import type { BrandingOut, DomainCheckOut, WorkspaceDetailOut } from '@/client/types.gen';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { notifyBrandingChanged } from '@/components/yvos/BrandingContext';
import { brandingBody,BrandingForm } from '@/components/yvos/BrandingForm';
import { detailFromError } from '@/lib/apiError';

const RESULTS: Record<DomainCheckOut['status'], string> = {
    connected: 'Connected. The domain opens this dashboard.',
    not_connected: 'The domain exists but does not open this dashboard yet. Check steps 1 and 2.',
    not_found: 'We cannot find this domain yet. Check step 1. A new record can take up to a day to show.',
};

export function WhiteLabelTab({ detail, onSaved, onToggle }: {
    detail: WorkspaceDetailOut;
    onSaved: (detail: WorkspaceDetailOut) => void;
    onToggle: (enabled: boolean) => Promise<void>;
}) {
    const [form, setForm] = useState<BrandingOut>(detail.branding);
    const [saving, setSaving] = useState(false);
    const [checking, setChecking] = useState(false);
    const [check, setCheck] = useState<DomainCheckOut | null>(null);
    const [host, setHost] = useState('');
    const on = !!detail.branding.white_label_enabled;
    const domain = detail.branding.custom_domain;
    const dirty = JSON.stringify(brandingBody(form)) !== JSON.stringify(brandingBody(detail.branding));

    useEffect(() => setHost(window.location.hostname), []);

    const save = async () => {
        setSaving(true);
        try {
            const res = await adminPutBrandingApiV1YvosAdminCustomersOrganizationIdBrandingPut({
                path: { organization_id: detail.organization_id },
                body: brandingBody(form),
            });
            if (res.error || !res.data) {
                toast.error(detailFromError(res.error, 'Could not save the brand.'));
                return;
            }
            setForm(res.data.branding);
            setCheck(null);
            onSaved(res.data);
            notifyBrandingChanged();
            toast.success(res.data.branding.white_label_enabled ? 'Saved. The customer sees it now.' : 'Saved. Turn white-label on to show it.');
        } finally {
            setSaving(false);
        }
    };

    const checkDomain = async () => {
        setChecking(true);
        const res = await adminCheckDomainApiV1YvosAdminCustomersOrganizationIdBrandingDomainCheckGet({
            path: { organization_id: detail.organization_id },
        });
        setChecking(false);
        if (res.error || !res.data) toast.error(detailFromError(res.error, 'Could not check the domain.'));
        else setCheck(res.data);
    };

    const copy = async (text: string) => {
        try {
            await navigator.clipboard.writeText(text);
            toast.success('Copied.');
        } catch {
            toast.error('Could not copy. Select the text and copy it.');
        }
    };

    return (
        <div className="space-y-6">
            <Card>
                <CardHeader className="flex flex-col items-start justify-between gap-4 space-y-0 sm:flex-row">
                    <div>
                        <CardTitle>White label</CardTitle>
                        <CardDescription>
                            When on, this customer and their team see their own brand instead of YourVoiceOS. They can also change it in
                            Settings. Turning it off hides the brand but keeps what is saved.
                        </CardDescription>
                    </div>
                    <div className="flex items-center gap-2">
                        <Label htmlFor="white-label-switch" className="text-sm">{on ? 'On' : 'Off'}</Label>
                        <Switch id="white-label-switch" aria-label="White-label" checked={on} onCheckedChange={(v) => void onToggle(v)} disabled={detail.deleted} />
                    </div>
                </CardHeader>
            </Card>

            <Card>
                <CardHeader>
                    <CardTitle>Brand</CardTitle>
                    <CardDescription>The logo and name show at the top of every page and on their sign-in page. The colour is used for buttons and links.</CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                    <BrandingForm
                        value={form}
                        onChange={(patch) => setForm((f) => ({ ...f, ...patch }))}
                        disabled={detail.deleted}
                        domainHint="Save it first, then follow the steps below."
                    />
                    <Button onClick={() => void save()} disabled={saving || detail.deleted || !dirty}>{saving ? 'Saving…' : 'Save brand'}</Button>
                </CardContent>
            </Card>

            {domain && (
                <Card>
                    <CardHeader>
                        <CardTitle>Connect their domain</CardTitle>
                        <CardDescription>Until this is done, the customer uses the normal address and sees their brand after signing in.</CardDescription>
                    </CardHeader>
                    <CardContent className="space-y-4 text-sm">
                        <ol className="list-decimal space-y-3 pl-5">
                            <li>
                                Ask the customer to add this record where they manage their domain:
                                <dl className="mt-2 grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-4 gap-y-1 rounded-md border p-3 font-mono text-xs">
                                    <dt className="text-muted-foreground">Type</dt><dd>CNAME</dd>
                                    <dt className="text-muted-foreground">Name</dt><dd className="break-all">{domain}</dd>
                                    <dt className="text-muted-foreground">Value</dt>
                                    <dd className="flex items-center gap-1 break-all">
                                        {host}
                                        <Button variant="ghost" size="icon" className="h-6 w-6" aria-label="Copy the value" onClick={() => void copy(host)}><Copy className="h-3 w-3" /></Button>
                                    </dd>
                                </dl>
                            </li>
                            <li>In your Cloudflare account, open your site, then SSL/TLS, then Custom Hostnames, and add <span className="break-all font-mono">{domain}</span>.</li>
                            <li>Press Check domain.</li>
                        </ol>
                        <div className="flex flex-wrap items-center gap-3">
                            <Button variant="outline" onClick={() => void checkDomain()} disabled={checking}>{checking ? 'Checking…' : 'Check domain'}</Button>
                            {check && (
                                <p role="status" className="flex items-center gap-2">
                                    {check.status === 'connected' ? <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" /> : <CircleAlert className="h-4 w-4 shrink-0 text-amber-600" />}
                                    {RESULTS[check.status]}
                                </p>
                            )}
                        </div>
                    </CardContent>
                </Card>
            )}
        </div>
    );
}

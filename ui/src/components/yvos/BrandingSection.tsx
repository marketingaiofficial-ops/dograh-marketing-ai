'use client';

/**
 * YourVoiceOS (fork add-on): white-label settings for this workspace: brand
 * name, logo, colour, links and an optional custom domain. Shown only
 * after a platform admin turned white-label on for the workspace.
 */

import { useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';

import { getBrandingApiV1YvosBrandingGet, putBrandingApiV1YvosBrandingPut } from '@/client/sdk.gen';
import type { BrandingOut } from '@/client/types.gen';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { useAccess } from '@/context/AccessContext';
import { Perm } from '@/lib/access/permissions';
import { detailFromError } from '@/lib/apiError';
import { useAuth } from '@/lib/auth';

import { notifyBrandingChanged } from './BrandingContext';
import { brandingBody,BrandingForm } from './BrandingForm';

export function BrandingSection() {
    const { user, loading: authLoading } = useAuth();
    const { can } = useAccess();
    const canEdit = can(Perm.ORG_MANAGE);
    const [form, setForm] = useState<BrandingOut | null>(null);
    const [saving, setSaving] = useState(false);
    const hasFetched = useRef(false);

    useEffect(() => {
        if (authLoading || !user || hasFetched.current) return;
        hasFetched.current = true;
        void getBrandingApiV1YvosBrandingGet().then((res) => {
            setForm(res.error || !res.data ? { hide_powered_by: false } : res.data);
        });
    }, [authLoading, user]);

    if (!form || !form.white_label_enabled) return null;

    const set = (patch: Partial<BrandingOut>) => setForm({ ...form, ...patch });

    const save = async () => {
        setSaving(true);
        try {
            const res = await putBrandingApiV1YvosBrandingPut({
                body: brandingBody(form),
            });
            if (res.error || !res.data) {
                toast.error(detailFromError(res.error, 'Could not save branding.'));
                return;
            }
            setForm(res.data);
            notifyBrandingChanged();
            toast.success('Branding saved.');
        } finally {
            setSaving(false);
        }
    };

    return (
        <Card>
            <CardHeader>
                <CardTitle>White-label</CardTitle>
                <CardDescription>Your own name, logo, colour and links in the dashboard, and an optional custom domain.</CardDescription>
            </CardHeader>
            <CardContent>
                <BrandingForm value={form} onChange={set} disabled={!canEdit} domainHint="Ask us to connect the domain. Its sign-in page then shows your brand." />
                {canEdit && <Button className="mt-4" onClick={() => void save()} disabled={saving}>{saving ? 'Saving…' : 'Save branding'}</Button>}
            </CardContent>
        </Card>
    );
}

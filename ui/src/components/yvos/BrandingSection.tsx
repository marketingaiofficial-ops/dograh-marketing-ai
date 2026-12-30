'use client';

/**
 * YourVoiceOS (fork add-on): white-label settings for this workspace (its
 * White label page): brand name, logo, colour, links and an optional custom domain. Shown only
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
import { DomainCard } from './DomainCard';
import { SignupsCard } from './SignupsCard';

export function BrandingSection() {
    const { user, loading: authLoading } = useAuth();
    const { can } = useAccess();
    const canEdit = can(Perm.ORG_MANAGE);
    const [form, setForm] = useState<BrandingOut | null>(null);
    const [saved, setSaved] = useState<BrandingOut | null>(null);
    const [saving, setSaving] = useState(false);
    const hasFetched = useRef(false);

    useEffect(() => {
        if (authLoading || !user || hasFetched.current) return;
        hasFetched.current = true;
        void getBrandingApiV1YvosBrandingGet().then((res) => {
            const loaded = res.error || !res.data ? { hide_powered_by: false } : res.data;
            setForm(loaded);
            setSaved(loaded);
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
            setSaved(res.data);
            notifyBrandingChanged();
            toast.success('Brand saved.');
        } finally {
            setSaving(false);
        }
    };

    return (
        <>
        <Card>
            <CardHeader>
                <CardTitle>Brand</CardTitle>
                <CardDescription>The logo and name show at the top of every page and on your sign-in page. The colour is used for buttons and links.</CardDescription>
            </CardHeader>
            <CardContent>
                <BrandingForm value={form} onChange={set} disabled={!canEdit} domainHint="Save it first, then follow the steps below." />
                {canEdit && <Button className="mt-4" onClick={() => void save()} disabled={saving}>{saving ? 'Saving…' : 'Save brand'}</Button>}
            </CardContent>
        </Card>
        {form.custom_domain && saved?.custom_domain && <DomainCard domain={saved.custom_domain} />}
        {canEdit && <SignupsCard />}
        </>
    );
}

'use client';

/**
 * YourVoiceOS (fork add-on): white-label settings for this workspace: brand
 * name, logo, colour, support email and an optional custom domain. Shown only
 * after a platform admin turned white-label on for the workspace.
 */

import { useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';

import { getBrandingApiV1YvosBrandingGet, putBrandingApiV1YvosBrandingPut } from '@/client/sdk.gen';
import type { BrandingOut } from '@/client/types.gen';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { useAccess } from '@/context/AccessContext';
import { Perm } from '@/lib/access/permissions';
import { detailFromError } from '@/lib/apiError';
import { useAuth } from '@/lib/auth';

import { notifyBrandingChanged } from './BrandingContext';

const MAX_LOGO_BYTES = 200 * 1024;

export function BrandingSection() {
    const { user, loading: authLoading } = useAuth();
    const { can } = useAccess();
    const canEdit = can(Perm.ORG_MANAGE);
    const [form, setForm] = useState<BrandingOut | null>(null);
    const [saving, setSaving] = useState(false);
    const fileInputRef = useRef<HTMLInputElement>(null);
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

    const onLogo = (file: File | undefined) => {
        if (!file) return;
        if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) {
            toast.error('Use a PNG, JPG or WebP logo.');
            return;
        }
        if (file.size > MAX_LOGO_BYTES) {
            toast.error('Logo must be under 200 KB.');
            return;
        }
        const reader = new FileReader();
        reader.onload = () => set({ logo_url: String(reader.result) });
        reader.readAsDataURL(file);
    };

    const save = async () => {
        setSaving(true);
        try {
            const res = await putBrandingApiV1YvosBrandingPut({
                body: {
                    brand_name: form.brand_name || null,
                    logo_url: form.logo_url || null,
                    primary_color: form.primary_color || null,
                    support_email: form.support_email || null,
                    hide_powered_by: !!form.hide_powered_by,
                    custom_domain: form.custom_domain || null,
                },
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
                <CardDescription>Your own name, logo and colour in the dashboard, and an optional custom domain.</CardDescription>
            </CardHeader>
            <CardContent>
        <div className="grid gap-4 md:grid-cols-2">
            <div className="space-y-1">
                <Label htmlFor="yvos-brand-name">Brand name</Label>
                <Input id="yvos-brand-name" placeholder="YourVoiceOS" value={form.brand_name ?? ''} maxLength={60} onChange={(e) => set({ brand_name: e.target.value })} disabled={!canEdit} />
            </div>
            <div className="space-y-1">
                <Label htmlFor="yvos-brand-color">Brand colour</Label>
                <div className="flex items-center gap-2">
                    <input
                        type="color"
                        aria-label="Pick brand colour"
                        value={form.primary_color || '#6366f1'}
                        onChange={(e) => set({ primary_color: e.target.value })}
                        disabled={!canEdit}
                        className="h-9 w-12 cursor-pointer rounded border border-input bg-transparent"
                    />
                    <Input id="yvos-brand-color" placeholder="#6366f1" value={form.primary_color ?? ''} maxLength={7} onChange={(e) => set({ primary_color: e.target.value })} disabled={!canEdit} className="font-mono" />
                </div>
            </div>
            <div className="space-y-1">
                <Label>Logo</Label>
                <div className="flex items-center gap-3">
                    {form.logo_url ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img src={form.logo_url} alt="Brand logo" className="h-9 w-9 rounded object-contain ring-1 ring-border" />
                    ) : (
                        <div className="flex h-9 w-9 items-center justify-center rounded bg-muted text-xs text-muted-foreground">-</div>
                    )}
                    <input ref={fileInputRef} type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={(e) => onLogo(e.target.files?.[0])} />
                    <Button variant="outline" size="sm" onClick={() => fileInputRef.current?.click()} disabled={!canEdit}>Upload</Button>
                    {form.logo_url && (
                        <Button variant="ghost" size="sm" onClick={() => set({ logo_url: null })} disabled={!canEdit}>Remove</Button>
                    )}
                </div>
                <p className="text-xs text-muted-foreground">PNG, JPG or WebP, under 200 KB. Or paste an https link below.</p>
                <Input
                    aria-label="Logo link"
                    placeholder="https://…/logo.png"
                    value={form.logo_url?.startsWith('data:') ? '' : (form.logo_url ?? '')}
                    onChange={(e) => set({ logo_url: e.target.value })}
                    disabled={!canEdit}
                />
            </div>
            <div className="space-y-1">
                <Label htmlFor="yvos-support">Support email</Label>
                <Input id="yvos-support" type="email" value={form.support_email ?? ''} onChange={(e) => set({ support_email: e.target.value })} disabled={!canEdit} />
            </div>
            <div className="space-y-1">
                <Label htmlFor="yvos-domain">Custom domain (optional)</Label>
                <Input id="yvos-domain" placeholder="app.youragency.com" value={form.custom_domain ?? ''} onChange={(e) => set({ custom_domain: e.target.value })} disabled={!canEdit} className="font-mono" />
                <p className="text-xs text-muted-foreground">Point the domain at this dashboard. Its sign-in page then shows your brand.</p>
            </div>
            <div className="flex items-center gap-3 self-start pt-6">
                <Switch id="yvos-hide-powered" checked={!!form.hide_powered_by} onCheckedChange={(v) => set({ hide_powered_by: v })} disabled={!canEdit} />
                <Label htmlFor="yvos-hide-powered">Hide &quot;Powered by YourVoiceOS&quot;</Label>
            </div>
            {canEdit && (
                <div className="md:col-span-2">
                    <Button onClick={() => void save()} disabled={saving}>{saving ? 'Saving…' : 'Save branding'}</Button>
                </div>
            )}
        </div>
            </CardContent>
        </Card>
    );
}

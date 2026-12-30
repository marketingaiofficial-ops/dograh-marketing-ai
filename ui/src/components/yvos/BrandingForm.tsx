'use client';

/** YourVoiceOS (fork add-on): the white-label fields. */

import { useRef } from 'react';
import { toast } from 'sonner';

import type { BrandingIn, BrandingOut } from '@/client/types.gen';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';

const MAX_LOGO_BYTES = 200 * 1024;

/** What gets saved: empty boxes clear the value. */
export function brandingBody(value: BrandingOut): BrandingIn {
    return {
        brand_name: value.brand_name || null,
        logo_url: value.logo_url || null,
        primary_color: value.primary_color || null,
        support_email: value.support_email || null,
        privacy_url: value.privacy_url || null,
        terms_url: value.terms_url || null,
        hide_powered_by: !!value.hide_powered_by,
        allow_signup: value.allow_signup !== false,
        custom_domain: value.custom_domain || null,
    };
}

export function BrandingForm({ value, onChange, disabled, domainHint }: {
    value: BrandingOut;
    onChange: (patch: Partial<BrandingOut>) => void;
    disabled?: boolean;
    domainHint: string;
}) {
    const fileInputRef = useRef<HTMLInputElement>(null);
    const set = onChange;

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

    return (
        <div className="grid gap-4 md:grid-cols-2">
            <div className="space-y-1">
                <Label htmlFor="yvos-brand-name">Brand name</Label>
                <Input id="yvos-brand-name" data-keep-name placeholder="YourVoiceOS" value={value.brand_name ?? ''} maxLength={60} onChange={(e) => set({ brand_name: e.target.value })} disabled={disabled} />
            </div>
            <div className="space-y-1">
                <Label htmlFor="yvos-brand-color">Brand colour</Label>
                <div className="flex items-center gap-2">
                    <input
                        type="color"
                        aria-label="Pick brand colour"
                        value={value.primary_color || '#6366f1'}
                        onChange={(e) => set({ primary_color: e.target.value })}
                        disabled={disabled}
                        className="h-9 w-12 cursor-pointer rounded border border-input bg-transparent"
                    />
                    <Input id="yvos-brand-color" placeholder="#6366f1" value={value.primary_color ?? ''} maxLength={7} onChange={(e) => set({ primary_color: e.target.value })} disabled={disabled} className="font-mono" />
                </div>
            </div>
            <div className="space-y-1">
                <Label>Logo</Label>
                <div className="flex items-center gap-3">
                    {value.logo_url ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img src={value.logo_url} alt="Brand logo" className="h-9 max-w-32 rounded object-contain ring-1 ring-border" />
                    ) : (
                        <div className="flex h-9 w-9 items-center justify-center rounded bg-muted text-xs text-muted-foreground">-</div>
                    )}
                    <input ref={fileInputRef} type="file" accept="image/png,image/jpeg,image/webp" className="hidden" onChange={(e) => onLogo(e.target.files?.[0])} />
                    <Button variant="outline" size="sm" onClick={() => fileInputRef.current?.click()} disabled={disabled}>Upload</Button>
                    {value.logo_url && (
                        <Button variant="ghost" size="sm" onClick={() => set({ logo_url: null })} disabled={disabled}>Remove</Button>
                    )}
                </div>
                <p className="text-xs text-muted-foreground">PNG, JPG or WebP, under 200 KB. 350 × 180 pixels looks best. Or paste an https link below.</p>
                <Input
                    aria-label="Logo link"
                    placeholder="https://…/logo.png"
                    value={value.logo_url?.startsWith('data:') ? '' : (value.logo_url ?? '')}
                    onChange={(e) => set({ logo_url: e.target.value })}
                    disabled={disabled}
                />
            </div>
            <div className="space-y-1">
                <Label htmlFor="yvos-support">Support email</Label>
                <Input id="yvos-support" type="email" value={value.support_email ?? ''} onChange={(e) => set({ support_email: e.target.value })} disabled={disabled} />
            </div>
            <div className="space-y-1">
                <Label htmlFor="yvos-privacy">Privacy policy link</Label>
                <Input id="yvos-privacy" type="url" placeholder="https://youragency.com/privacy" value={value.privacy_url ?? ''} maxLength={500} onChange={(e) => set({ privacy_url: e.target.value })} disabled={disabled} />
            </div>
            <div className="space-y-1">
                <Label htmlFor="yvos-terms">Terms link</Label>
                <Input id="yvos-terms" type="url" placeholder="https://youragency.com/terms" value={value.terms_url ?? ''} maxLength={500} onChange={(e) => set({ terms_url: e.target.value })} disabled={disabled} />
            </div>
            <div className="space-y-1">
                <Label htmlFor="yvos-domain">Custom domain (optional)</Label>
                <Input id="yvos-domain" placeholder="app.youragency.com" value={value.custom_domain ?? ''} onChange={(e) => set({ custom_domain: e.target.value })} disabled={disabled} className="font-mono" />
                <p className="text-xs text-muted-foreground">{domainHint}</p>
            </div>
            <div className="space-y-4 self-start pt-6">
                <div className="flex items-center gap-3">
                    <Switch id="yvos-hide-powered" checked={!!value.hide_powered_by} onCheckedChange={(v) => set({ hide_powered_by: v })} disabled={disabled} />
                    <Label htmlFor="yvos-hide-powered" data-keep-name>Hide &quot;Powered by YourVoiceOS&quot; on the sign-in page</Label>
                </div>
                <div>
                    <div className="flex items-center gap-3">
                        <Switch id="yvos-allow-signup" checked={value.allow_signup !== false} onCheckedChange={(v) => set({ allow_signup: v })} disabled={disabled} />
                        <Label htmlFor="yvos-allow-signup">Show a Sign up button on your domain</Label>
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground">Each person who signs up gets their own separate workspace in your brand. They don&apos;t see yours.</p>
                </div>
            </div>
        </div>
    );
}

'use client';

/**
 * YourVoiceOS (fork add-on): the brand shown in the app header. A signed-in
 * member sees their workspace's branding; anyone else on a custom domain sees
 * the branding saved for that domain. Falls back to YourVoiceOS.
 */

import { useEffect, useState } from 'react';

import { getBrandingApiV1YvosBrandingGet, publicBrandingApiV1PublicYvosBrandingGet } from '@/client/sdk.gen';
import type { BrandingOut } from '@/client/types.gen';
import { useAuth } from '@/lib/auth';

export const DEFAULT_BRAND_NAME = 'YourVoiceOS';
const CHANGED_EVENT = 'yvos-branding-changed';

export function notifyBrandingChanged(): void {
    if (typeof window !== 'undefined') window.dispatchEvent(new Event(CHANGED_EVENT));
}

export function useBranding(): BrandingOut | null {
    const { user, loading } = useAuth();
    const [branding, setBranding] = useState<BrandingOut | null>(null);
    const [version, setVersion] = useState(0);

    useEffect(() => {
        const bump = () => setVersion((v) => v + 1);
        window.addEventListener(CHANGED_EVENT, bump);
        return () => window.removeEventListener(CHANGED_EVENT, bump);
    }, []);

    useEffect(() => {
        if (loading) return;
        let cancelled = false;
        const request = user
            ? getBrandingApiV1YvosBrandingGet()
            : publicBrandingApiV1PublicYvosBrandingGet({ query: { host: window.location.hostname } });
        void request
            .then((res) => {
                if (!cancelled) setBranding(res.error ? null : (res.data ?? null));
            })
            .catch(() => undefined);
        return () => {
            cancelled = true;
        };
    }, [loading, user, version]);

    return branding;
}

/** The name customers see: their white-label brand when it is on, otherwise ours. */
export function useBrandName(): string {
    const branding = useBranding();
    return (branding?.white_label_enabled && branding.brand_name) || DEFAULT_BRAND_NAME;
}

export function BrandMark() {
    const { user } = useAuth();
    const loaded = useBranding();
    // Signed in: only when a platform admin turned white-label on. Public
    // lookups only ever return a brand for such workspaces.
    const branding = user && !loaded?.white_label_enabled ? null : loaded;
    const name = branding?.brand_name || DEFAULT_BRAND_NAME;
    return (
        <span className="flex items-center gap-2">
            {branding?.logo_url && (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={branding.logo_url} alt="" className="h-6 w-6 rounded object-contain" />
            )}
            <span style={branding?.primary_color ? { color: branding.primary_color } : undefined}>{name}</span>
        </span>
    );
}

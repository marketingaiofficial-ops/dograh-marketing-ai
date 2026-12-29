'use client';

/**
 * YourVoiceOS (fork add-on): the brand the whole app wears. A signed-in
 * member sees their workspace's branding; anyone else on a custom domain sees
 * the branding saved for that domain. Falls back to YourVoiceOS.
 *
 * The provider loads it once and applies the name (browser tab), icon and
 * colour. Without a provider everything shows YourVoiceOS.
 */

import { createContext, type ReactNode, useContext, useEffect, useMemo, useState } from 'react';

import { getBrandingApiV1YvosBrandingGet, publicBrandingApiV1PublicYvosBrandingGet } from '@/client/sdk.gen';
import type { BrandingOut } from '@/client/types.gen';
import { useAuth } from '@/lib/auth';
import { brandColorCss } from '@/lib/brandColor';

export const DEFAULT_BRAND_NAME = 'YourVoiceOS';
const CHANGED_EVENT = 'yvos-branding-changed';

export function notifyBrandingChanged(): void {
    if (typeof window !== 'undefined') window.dispatchEvent(new Event(CHANGED_EVENT));
}

interface BrandState {
    /** The white-label brand in force, or null for our own. */
    brand: BrandingOut | null;
    /** False until we know which brand to show, so ours never flashes first. */
    ready: boolean;
}

const BrandContext = createContext<BrandState>({ brand: null, ready: true });

export const useBrand = () => useContext(BrandContext);

export function BrandingProvider({ children }: { children: ReactNode }) {
    const { user, loading } = useAuth();
    const [state, setState] = useState<BrandState>({ brand: null, ready: false });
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
                if (cancelled) return;
                const loaded = res.error ? null : (res.data ?? null);
                // Signed in: only when a platform admin turned white-label on.
                // Public lookups only ever return a brand for such workspaces.
                const shown = user ? loaded?.white_label_enabled : loaded?.brand_name || loaded?.logo_url || loaded?.primary_color;
                setState({ brand: shown ? loaded : null, ready: true });
            })
            .catch(() => {
                if (!cancelled) setState((s) => ({ ...s, ready: true }));
            });
        return () => {
            cancelled = true;
        };
    }, [loading, user, version]);

    const { brand } = state;
    useBrandTab(brand?.brand_name, brand?.logo_url);
    const css = useMemo(() => brandColorCss(brand?.primary_color), [brand?.primary_color]);

    return (
        <BrandContext.Provider value={state}>
            {css && <style data-yvos-brand="">{css}</style>}
            {children}
        </BrandContext.Provider>
    );
}

/** Browser tab: the brand's name in every page title, and its logo as icon. */
function useBrandTab(name: string | null | undefined, logo: string | null | undefined) {
    useEffect(() => {
        if (!name) return;
        const apply = () => {
            if (document.title.includes(DEFAULT_BRAND_NAME)) document.title = document.title.replaceAll(DEFAULT_BRAND_NAME, name);
        };
        // A brand that contains our own name would be replaced forever.
        if (name.includes(DEFAULT_BRAND_NAME)) return;
        apply();
        // Pages set their own title as people move around.
        const watch = new MutationObserver(apply);
        watch.observe(document.head, { childList: true, subtree: true, characterData: true });
        return () => watch.disconnect();
    }, [name]);

    useEffect(() => {
        if (!logo) return;
        const icons = Array.from(document.querySelectorAll<HTMLLinkElement>('link[rel~="icon"]'));
        const before = icons.map((i) => i.href);
        icons.forEach((i) => { i.href = logo; });
        return () => icons.forEach((i, n) => { i.href = before[n]; });
    }, [logo]);
}

/** The name customers see: their white-label brand when it is on, otherwise ours. */
export function useBrandName(): string {
    return useBrand().brand?.brand_name || DEFAULT_BRAND_NAME;
}

export function BrandMark() {
    const { brand, ready } = useBrand();
    const name = useBrandName();
    return (
        <span className={`flex items-center gap-2 ${ready ? '' : 'invisible'}`}>
            {brand?.logo_url && (
                // eslint-disable-next-line @next/next/no-img-element
                <img src={brand.logo_url} alt="" className="h-6 max-w-32 rounded object-contain" />
            )}
            <span className={brand?.primary_color ? 'text-primary' : undefined}>{name}</span>
        </span>
    );
}

/** The brand's own support, privacy and terms links. Nothing for our own brand. */
export function BrandLinks({ className }: { className?: string }) {
    const { brand } = useBrand();
    if (!brand) return null;
    const links = [
        brand.support_email && { label: 'Support', href: `mailto:${brand.support_email}` },
        brand.privacy_url && { label: 'Privacy', href: brand.privacy_url },
        brand.terms_url && { label: 'Terms', href: brand.terms_url },
    ].filter((l): l is { label: string; href: string } => !!l);
    if (!links.length) return null;
    return (
        <span className={`flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground ${className ?? ''}`}>
            {links.map((l) => (
                <a key={l.label} href={l.href} target={l.href.startsWith('https') ? '_blank' : undefined} rel="noopener noreferrer" className="hover:text-foreground hover:underline">{l.label}</a>
            ))}
        </span>
    );
}

/** Under the sign-in form on a customer's own domain. */
export function BrandFooter() {
    const { brand } = useBrand();
    if (!brand) return null;
    return (
        <div className="space-y-2 text-center text-xs text-muted-foreground empty:hidden">
            <BrandLinks className="justify-center" />
            {!brand.hide_powered_by && <p>Powered by {DEFAULT_BRAND_NAME}</p>}
        </div>
    );
}

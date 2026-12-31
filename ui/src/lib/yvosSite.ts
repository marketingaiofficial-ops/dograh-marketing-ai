import type { Metadata } from "next";
import { headers } from "next/headers";
import { cache } from "react";

import type { BrandingOut, PublicSiteOut } from "@/client/types.gen";
import { getServerBackendUrl } from "@/lib/apiClient";

async function read<T>(path: string): Promise<T | null> {
    try {
        const response = await fetch(`${getServerBackendUrl()}/api/v1/public/yvos/${path}`, {
            cache: "no-store",
            signal: AbortSignal.timeout(5000),
        });
        return response.ok ? ((await response.json()) as T) : null;
    } catch {
        return null;
    }
}

/** Is the page open on a white-label customer's address? These pages are about
 * us, so there they do not exist. */
async function onCustomerAddress(): Promise<boolean> {
    const host = ((await headers()).get("host") ?? "").replace(/:\d+$/, "");
    if (!host) return false;
    const brand = await read<BrandingOut>(`branding?host=${encodeURIComponent(host)}`);
    return Boolean(brand?.brand_name || brand?.logo_url || brand?.primary_color);
}

/** Seller details for the public pages, or null while they are switched off. */
export const getPublicSite = cache(async (): Promise<PublicSiteOut | null> => {
    const [site, theirs] = await Promise.all([read<PublicSiteOut>("site"), onCustomerAddress()]);
    return site?.enabled && !theirs ? site : null;
});

/** The tab of a public page. A page that is not there does not carry our name. */
export async function publicPageMetadata(title: string, description?: string, pricing = false): Promise<Metadata> {
    const site = await getPublicSite();
    return site && (!pricing || site.pricing) ? { title: `${title} · YourVoiceOS`, description } : { title: "Page not found", description: "" };
}

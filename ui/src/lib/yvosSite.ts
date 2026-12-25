import type { PublicSiteOut } from "@/client/types.gen";
import { getServerBackendUrl } from "@/lib/apiClient";

/** Seller details for the public pages, or null while they are switched off. */
export async function getPublicSite(): Promise<PublicSiteOut | null> {
    try {
        const response = await fetch(`${getServerBackendUrl()}/api/v1/public/yvos/site`, {
            cache: "no-store",
            signal: AbortSignal.timeout(5000),
        });
        if (!response.ok) return null;
        const site = (await response.json()) as PublicSiteOut;
        return site.enabled ? site : null;
    } catch {
        return null;
    }
}

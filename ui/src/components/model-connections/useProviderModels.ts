"use client";

import { useContext, useEffect, useState } from "react";

import { getModelsApiV1UserConfigurationsModelsProviderGet } from "@/client/sdk.gen";
import { AuthContext } from "@/lib/auth/providers/AuthProvider";

import type { ServiceRole } from "./types";

// Shared across pickers so each connection's list is fetched once per page.
const modelCatalogCache = new Map<string, string[]>();

/**
 * Every model the saved connection's key can use for a role, asked live from
 * the provider where it has a list-models API. Returns undefined while
 * loading, for Dograh's own models, or when the list is unavailable, so the
 * caller keeps the built-in options.
 */
export function useProviderModels(
    provider: string | undefined,
    providerConnectionUuid: string | undefined,
    connectionRevision: number | undefined,
    role: ServiceRole | undefined,
    enabled = true,
): string[] | undefined {
    // Read the context directly: provider forms also render outside an
    // AuthProvider (e.g. connection editors in tests), where there is simply
    // no live list to fetch.
    const auth = useContext(AuthContext);
    const authLoading = auth?.loading ?? true;
    const userId = auth?.user?.id;
    const active = Boolean(enabled && provider && provider !== "dograh" && providerConnectionUuid && role && !authLoading && userId);
    const cacheKey = active ? [userId, provider, providerConnectionUuid, connectionRevision ?? "", role].join(":") : null;
    const [models, setModels] = useState<string[] | undefined>(() => (cacheKey ? modelCatalogCache.get(cacheKey) : undefined));

    useEffect(() => {
        if (!cacheKey || !provider || !role) {
            setModels(undefined);
            return;
        }
        const cached = modelCatalogCache.get(cacheKey);
        if (cached) {
            setModels(cached);
            return;
        }
        setModels(undefined);
        let current = true;
        const controller = new AbortController();
        (async () => {
            try {
                const response = await getModelsApiV1UserConfigurationsModelsProviderGet({
                    path: { provider },
                    query: { role, provider_connection_uuid: providerConnectionUuid },
                    signal: controller.signal,
                });
                if (!current || response.error || response.data?.source !== "live") return;
                const ids = response.data.models.map(model => model.model_id);
                if (!ids.length) return;
                modelCatalogCache.set(cacheKey, ids);
                setModels(ids);
            } catch {
                // Keep the built-in options when the provider can't be reached.
            }
        })();
        return () => {
            current = false;
            controller.abort();
        };
    }, [cacheKey, provider, providerConnectionUuid, role]);

    return models;
}

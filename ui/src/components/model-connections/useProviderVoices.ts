"use client";

import { useContext, useEffect, useState } from "react";

import { getVoicesApiV1UserConfigurationsVoicesProviderGet } from "@/client/sdk.gen";
import { AuthContext } from "@/lib/auth/providers/AuthProvider";

/**
 * Providers whose voice field keeps its built-in list but can also show the
 * voices the saved connection's key can use, asked live from the provider.
 * Providers with their own voice browser (voice_catalog) are not listed here.
 */
export const LIVE_VOICE_PROVIDERS = new Set([
    "google",
    "azure_speech",
    "inworld",
    "smallest",
    "minimax",
    "camb",
    "speechify",
    "murf",
    "ultravox_realtime",
]);

export type LiveVoices = { ids: string[]; labels: Record<string, string> };

// Shared across pickers so each connection's list is fetched once per page.
const voiceCatalogCache = new Map<string, LiveVoices>();

function voiceLabel(voice: { voice_id: string; name: string; language?: string | null; gender?: string | null }) {
    const details = [voice.language, voice.gender].filter(Boolean).join(", ");
    const title = voice.name && voice.name !== voice.voice_id ? `${voice.name} (${voice.voice_id})` : voice.voice_id;
    return details ? `${title} · ${details}` : title;
}

/**
 * Returns undefined while loading or when the list is unavailable, so the
 * caller keeps the built-in options exactly as before.
 */
export function useProviderVoices(
    provider: string | undefined,
    providerConnectionUuid: string | undefined,
    connectionRevision: number | undefined,
    model: string | undefined,
    language: string | undefined,
    enabled = true,
): LiveVoices | undefined {
    const auth = useContext(AuthContext);
    const authLoading = auth?.loading ?? true;
    const userId = auth?.user?.id;
    const active = Boolean(enabled && provider && LIVE_VOICE_PROVIDERS.has(provider) && providerConnectionUuid && !authLoading && userId);
    const cacheKey = active ? [userId, provider, providerConnectionUuid, connectionRevision ?? "", model ?? "", language ?? ""].join(":") : null;
    const [voices, setVoices] = useState<LiveVoices | undefined>(() => (cacheKey ? voiceCatalogCache.get(cacheKey) : undefined));

    useEffect(() => {
        if (!cacheKey || !provider) {
            setVoices(undefined);
            return;
        }
        const cached = voiceCatalogCache.get(cacheKey);
        if (cached) {
            setVoices(cached);
            return;
        }
        setVoices(undefined);
        let current = true;
        const controller = new AbortController();
        (async () => {
            try {
                const response = await getVoicesApiV1UserConfigurationsVoicesProviderGet({
                    path: { provider: provider as never },
                    query: { provider_connection_uuid: providerConnectionUuid, model: model || undefined, language: language || undefined },
                    signal: controller.signal,
                });
                if (!current || response.error || !response.data?.voices?.length) return;
                const result: LiveVoices = { ids: [], labels: {} };
                for (const voice of response.data.voices) {
                    if (result.labels[voice.voice_id]) continue;
                    result.ids.push(voice.voice_id);
                    result.labels[voice.voice_id] = voiceLabel(voice);
                }
                voiceCatalogCache.set(cacheKey, result);
                setVoices(result);
            } catch {
                // Keep the built-in options when the provider can't be reached.
            }
        })();
        return () => {
            current = false;
            controller.abort();
        };
    }, [cacheKey, provider, providerConnectionUuid, model, language]);

    return voices;
}

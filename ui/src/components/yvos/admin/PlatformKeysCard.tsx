'use client';

/**
 * YourVoiceOS (fork add-on): share the platform's own provider keys with a
 * customer workspace, and choose whether the platform pays the providers for
 * this customer's calls (counts toward the margin on the Profit page).
 */

import { KeyRound } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { toast } from 'sonner';

import {
    adminCustomerPlatformKeysApiV1YvosAdminCustomersOrganizationIdPlatformKeysGet,
    adminPlatformKeySourcesApiV1YvosAdminPlatformKeysSourcesGet,
    adminSetPlatformPaysApiV1YvosAdminCustomersOrganizationIdProviderCostsPut,
    adminSharePlatformKeysApiV1YvosAdminCustomersOrganizationIdPlatformKeysPost,
    adminUnsharePlatformKeyApiV1YvosAdminCustomersOrganizationIdPlatformKeysSourceUuidDelete,
} from '@/client/sdk.gen';
import type { PlatformKeySourceOut, PlatformKeysOut } from '@/client/types.gen';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Checkbox } from '@/components/ui/checkbox';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { detailFromError } from '@/lib/apiError';

export function PlatformKeysCard({ orgId }: { orgId: number }) {
    const [data, setData] = useState<PlatformKeysOut | null>(null);
    const [sources, setSources] = useState<PlatformKeySourceOut[]>([]);
    const [picked, setPicked] = useState<string[]>([]);
    const [copySetup, setCopySetup] = useState(true);
    const [busy, setBusy] = useState(false);

    const load = useCallback(async () => {
        const path = { organization_id: orgId };
        const [k, s] = await Promise.all([
            adminCustomerPlatformKeysApiV1YvosAdminCustomersOrganizationIdPlatformKeysGet({ path }),
            adminPlatformKeySourcesApiV1YvosAdminPlatformKeysSourcesGet(),
        ]);
        setData(k.data ?? null);
        setSources(s.data ?? []);
    }, [orgId]);

    useEffect(() => {
        void load();
    }, [load]);

    const sharedSources = new Set((data?.shared ?? []).map((s) => s.source_connection_uuid));
    const available = sources.filter((s) => !sharedSources.has(s.uuid));

    const share = async () => {
        if (!picked.length) return;
        setBusy(true);
        const res = await adminSharePlatformKeysApiV1YvosAdminCustomersOrganizationIdPlatformKeysPost({
            path: { organization_id: orgId },
            body: { connection_uuids: picked, copy_default_setup: copySetup },
        });
        setBusy(false);
        if (res.error || !res.data) {
            toast.error(detailFromError(res.error, 'Could not share the keys.'));
            return;
        }
        toast.success(
            res.data.default_setup_uuid
                ? 'Keys shared and your voice setup copied as their default.'
                : 'Keys shared. The customer can now pick them on their Models page.',
        );
        setPicked([]);
        await load();
    };

    const unshare = async (sourceUuid: string) => {
        const res = await adminUnsharePlatformKeyApiV1YvosAdminCustomersOrganizationIdPlatformKeysSourceUuidDelete({
            path: { organization_id: orgId, source_uuid: sourceUuid },
        });
        if (res.error) toast.error(detailFromError(res.error, 'Could not remove the key.'));
        else toast.success('Key removed from this workspace.');
        await load();
    };

    const setPays = async (value: boolean) => {
        const res = await adminSetPlatformPaysApiV1YvosAdminCustomersOrganizationIdProviderCostsPut({
            path: { organization_id: orgId },
            body: { platform_pays_providers: value },
        });
        if (res.error || !res.data) {
            toast.error(detailFromError(res.error, 'Could not change this setting.'));
            return;
        }
        setData(res.data);
    };

    return (
        <Card>
            <CardHeader className="flex flex-col items-start justify-between gap-4 space-y-0 sm:flex-row">
                <div>
                    <CardTitle className="flex items-center gap-2"><KeyRound className="h-4 w-4" />Platform keys</CardTitle>
                    <CardDescription>
                        Run this customer&apos;s calls on your own Sarvam, Gemini and other keys. They can use the keys but never see, change or remove them.
                    </CardDescription>
                </div>
                {data?.platform_pays_providers != null && (
                    <div className="flex shrink-0 items-center gap-2">
                        <Label htmlFor="platform-pays" className="text-sm">We pay providers</Label>
                        <Switch id="platform-pays" aria-label="We pay providers" checked={data.platform_pays_providers} onCheckedChange={(v) => void setPays(v)} />
                    </div>
                )}
            </CardHeader>
            <CardContent className="space-y-4">
                {data?.platform_pays_providers === false && (
                    <p className="text-xs text-muted-foreground">Off: this customer brings their own keys, so their calls count as zero provider cost on the Profit page.</p>
                )}
                {(data?.shared ?? []).length > 0 ? (
                    <ul className="divide-y rounded-md border">
                        {data!.shared.map((s) => (
                            <li key={s.connection_uuid} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
                                <span>
                                    <span className="font-medium">{s.name}</span>
                                    <Badge variant="secondary" className="ml-2">{s.provider}</Badge>
                                    {!s.is_active && <Badge variant="outline" className="ml-2">Archived</Badge>}
                                </span>
                                <Button size="sm" variant="ghost" className="text-destructive" onClick={() => void unshare(s.source_connection_uuid)}>
                                    Remove
                                </Button>
                            </li>
                        ))}
                    </ul>
                ) : (
                    <p className="text-sm text-muted-foreground">No platform keys shared yet.</p>
                )}
                {available.length > 0 ? (
                    <div className="space-y-3 rounded-md border p-3">
                        <p className="text-sm font-medium">Share keys from your workspace</p>
                        {available.map((s) => (
                            <label key={s.uuid} className="flex items-center gap-2 text-sm">
                                <Checkbox
                                    checked={picked.includes(s.uuid)}
                                    onCheckedChange={(v) => setPicked((p) => (v ? [...p, s.uuid] : p.filter((x) => x !== s.uuid)))}
                                    aria-label={s.name}
                                />
                                {s.name}
                                <Badge variant="secondary">{s.provider}</Badge>
                            </label>
                        ))}
                        <label className="flex items-center gap-2 text-sm text-muted-foreground">
                            <Checkbox checked={copySetup} onCheckedChange={(v) => setCopySetup(!!v)} aria-label="Copy my voice setup" />
                            Also copy my default voice setup (models and voice) and make it theirs if they have none
                        </label>
                        <Button size="sm" disabled={!picked.length || busy} onClick={() => void share()}>
                            Share {picked.length || ''} key{picked.length === 1 ? '' : 's'}
                        </Button>
                    </div>
                ) : (
                    sources.length === 0 && (
                        <p className="text-xs text-muted-foreground">Add your provider keys under Models in your own workspace first; they will show up here.</p>
                    )
                )}
            </CardContent>
        </Card>
    );
}

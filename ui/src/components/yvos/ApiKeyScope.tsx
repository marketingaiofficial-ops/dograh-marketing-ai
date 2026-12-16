'use client';

/**
 * YourVoiceOS (fork add-on): limit what an API key may do. A key with no
 * limit keeps acting with its creator's whole role, exactly as before.
 */

import { ShieldCheck } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';

import { getApiKeyScopesApiV1YvosApiKeyScopesGet, setApiKeyScopeApiV1YvosApiKeysApiKeyIdScopePut } from '@/client/sdk.gen';
import type { ApiKeyScopesOut } from '@/client/types.gen';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Label } from '@/components/ui/label';
import { detailFromError } from '@/lib/apiError';
import { useAuth } from '@/lib/auth';

export const PERMISSION_LABELS: Record<string, string> = {
    'workflows.read': 'See agents',
    'workflows.write': 'Edit agents',
    'workflows.publish': 'Publish agents',
    'calls.read': 'See call logs',
    'calls.content.read': 'Read transcripts and recordings',
    'calls.create': 'Start calls',
    'campaigns.read': 'See campaigns',
    'campaigns.write': 'Edit campaigns',
    'campaigns.run': 'Run campaigns',
    'settings.read': 'Read settings',
};

const PRESET_LABELS: Record<string, string> = {
    start_calls: 'Start calls only',
    read_only: 'Read only',
    campaigns: 'Campaigns',
};

export function useApiKeyScopes() {
    const { user, loading } = useAuth();
    const [data, setData] = useState<ApiKeyScopesOut | null>(null);
    const hasFetched = useRef(false);

    useEffect(() => {
        if (loading || !user || hasFetched.current) return;
        hasFetched.current = true;
        // A failed check just leaves the limits hidden; the page works as before.
        void Promise.resolve()
            .then(() => getApiKeyScopesApiV1YvosApiKeyScopesGet())
            .then((res) => {
                if (res && !res.error && res.data) setData(res.data);
            })
            .catch(() => undefined);
    }, [loading, user]);

    return { scopes: data, setScopes: useCallback((d: ApiKeyScopesOut) => setData(d), []) };
}

export function ApiKeyScopeControl({
    apiKeyId,
    keyName,
    scopes,
    onChange,
}: {
    apiKeyId: number;
    keyName: string;
    scopes: ApiKeyScopesOut | null;
    onChange: (d: ApiKeyScopesOut) => void;
}) {
    const [open, setOpen] = useState(false);
    const [limited, setLimited] = useState(false);
    const [picked, setPicked] = useState<Set<string>>(new Set());
    const [saving, setSaving] = useState(false);

    if (!scopes || !scopes.enforced) return null;
    const current = scopes.scopes[String(apiKeyId)];

    const openDialog = () => {
        setLimited(!!current);
        setPicked(new Set(current ?? scopes.presets.start_calls ?? []));
        setOpen(true);
    };

    const toggle = (perm: string, on: boolean) => {
        const next = new Set(picked);
        if (on) next.add(perm);
        else next.delete(perm);
        setPicked(next);
    };

    const save = async () => {
        if (limited && picked.size === 0) {
            toast.error('Pick at least one action, or remove the limit.');
            return;
        }
        setSaving(true);
        try {
            const res = await setApiKeyScopeApiV1YvosApiKeysApiKeyIdScopePut({
                path: { api_key_id: apiKeyId },
                body: { permissions: limited ? Array.from(picked) : null },
            });
            if (res.error || !res.data) {
                toast.error(detailFromError(res.error, 'Could not save the limit.'));
                return;
            }
            onChange(res.data);
            setOpen(false);
            toast.success(limited ? 'Key limited.' : 'Limit removed.');
        } finally {
            setSaving(false);
        }
    };

    return (
        <>
            {current ? <Badge variant="outline">Limited</Badge> : null}
            <Button variant="outline" size="sm" onClick={openDialog}>
                <ShieldCheck className="mr-1 h-4 w-4" />
                Access
            </Button>
            <Dialog open={open} onOpenChange={setOpen}>
                <DialogContent>
                    <DialogHeader>
                        <DialogTitle>What can &quot;{keyName}&quot; do?</DialogTitle>
                        <DialogDescription>
                            A limited key can only do the actions you tick, and never more than its creator&apos;s role.
                        </DialogDescription>
                    </DialogHeader>
                    <div className="space-y-4">
                        <div className="flex gap-2">
                            <Button variant={!limited ? 'default' : 'outline'} size="sm" onClick={() => setLimited(false)}>Full access</Button>
                            <Button variant={limited ? 'default' : 'outline'} size="sm" onClick={() => setLimited(true)}>Limited</Button>
                        </div>
                        {limited && (
                            <>
                                <div className="flex flex-wrap gap-2">
                                    {Object.entries(scopes.presets).map(([name, perms]) => (
                                        <Button key={name} variant="secondary" size="sm" onClick={() => setPicked(new Set(perms))}>
                                            {PRESET_LABELS[name] ?? name}
                                        </Button>
                                    ))}
                                </div>
                                <div className="grid gap-2 sm:grid-cols-2">
                                    {scopes.scopable_permissions.map((perm) => (
                                        <div key={perm} className="flex items-center gap-2">
                                            <Checkbox id={`scope-${apiKeyId}-${perm}`} checked={picked.has(perm)} onCheckedChange={(v) => toggle(perm, v === true)} />
                                            <Label htmlFor={`scope-${apiKeyId}-${perm}`} className="font-normal">{PERMISSION_LABELS[perm] ?? perm}</Label>
                                        </div>
                                    ))}
                                </div>
                            </>
                        )}
                    </div>
                    <DialogFooter>
                        <Button variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
                        <Button onClick={() => void save()} disabled={saving}>{saving ? 'Saving…' : 'Save'}</Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>
        </>
    );
}

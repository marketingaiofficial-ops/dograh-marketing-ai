'use client';

/**
 * YourVoiceOS (fork add-on): turn on signed webhooks. Every webhook the
 * platform sends then carries a timestamp and an HMAC-SHA256 signature the
 * receiver (n8n, Pabbly, GHL, own server) can check.
 */

import { Copy } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';

import {
    disableWebhookSigningApiV1YvosWebhookSigningDelete,
    enableOrRotateWebhookSigningApiV1YvosWebhookSigningPost,
    getWebhookSigningApiV1YvosWebhookSigningGet,
} from '@/client/sdk.gen';
import type { WebhookSigningOut } from '@/client/types.gen';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { useAccess } from '@/context/AccessContext';
import { Perm } from '@/lib/access/permissions';
import { detailFromError } from '@/lib/apiError';
import { useAuth } from '@/lib/auth';
import { copyTextToClipboard } from '@/lib/clipboard';

export function WebhookSigningSection() {
    const { user, loading: authLoading } = useAuth();
    const { can } = useAccess();
    const [state, setState] = useState<WebhookSigningOut | null>(null);
    const [busy, setBusy] = useState(false);
    const hasFetched = useRef(false);

    useEffect(() => {
        if (authLoading || !user || hasFetched.current) return;
        hasFetched.current = true;
        void getWebhookSigningApiV1YvosWebhookSigningGet().then((res) => {
            if (!res.error && res.data) setState(res.data);
        });
    }, [authLoading, user]);

    if (!can(Perm.ORG_MANAGE)) {
        return <p className="text-sm text-muted-foreground">Only workspace admins can change webhook signing.</p>;
    }
    if (!state) return <p className="text-sm text-muted-foreground">Loading…</p>;

    const run = async (action: 'enable' | 'disable') => {
        if (action === 'disable' && !window.confirm('Stop signing webhooks? Receivers that check the signature will start rejecting them.')) return;
        if (action === 'enable' && state.enabled && !window.confirm('Make a new secret? The old one stops working right away.')) return;
        setBusy(true);
        try {
            const res = action === 'enable'
                ? await enableOrRotateWebhookSigningApiV1YvosWebhookSigningPost()
                : await disableWebhookSigningApiV1YvosWebhookSigningDelete();
            if (res.error || !res.data) {
                toast.error(detailFromError(res.error, 'Could not change webhook signing.'));
                return;
            }
            setState(res.data);
            toast.success(action === 'enable' ? 'Webhooks are now signed.' : 'Webhook signing is off.');
        } finally {
            setBusy(false);
        }
    };

    const copy = async (text: string) => {
        await copyTextToClipboard(text);
        toast.success('Copied');
    };

    return (
        <div className="space-y-4 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                    Status: {state.enabled ? <Badge>On</Badge> : <Badge variant="secondary">Off</Badge>}
                </div>
                <div className="flex gap-2">
                    <Button size="sm" onClick={() => void run('enable')} disabled={busy}>
                        {state.enabled ? 'New secret' : 'Turn on'}
                    </Button>
                    {state.enabled && (
                        <Button size="sm" variant="outline" onClick={() => void run('disable')} disabled={busy}>
                            Turn off
                        </Button>
                    )}
                </div>
            </div>
            {state.enabled && state.secret && (
                <div className="space-y-1">
                    <p className="text-muted-foreground">Signing secret</p>
                    <div className="flex items-center gap-2">
                        <code className="flex-1 truncate rounded bg-muted px-2 py-1 font-mono text-xs">{state.secret}</code>
                        <Button variant="ghost" size="icon" aria-label="Copy secret" onClick={() => void copy(state.secret ?? '')}>
                            <Copy className="h-4 w-4" />
                        </Button>
                    </div>
                </div>
            )}
            <div className="rounded-md bg-muted p-3 text-xs text-muted-foreground">
                Each webhook carries <code>{state.timestamp_header}</code> and <code>{state.signature_header}</code>{' '}
                (<code>v1=</code> + HMAC-SHA256 of <code>timestamp.body</code> with the secret). Reject a request when the
                signature does not match or the timestamp is more than 5 minutes old.
            </div>
        </div>
    );
}

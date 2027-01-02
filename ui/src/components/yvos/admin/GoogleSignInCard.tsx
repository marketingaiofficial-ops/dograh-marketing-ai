'use client';

// YourVoiceOS (fork, add-only): the platform admin switches Google sign-in on
// by saving the client ID made at Google. It is not a secret.

import { useEffect, useState } from 'react';
import { toast } from 'sonner';

import { googleSettingsApiV1YvosAdminGoogleSignInGet, saveGoogleSettingsApiV1YvosAdminGoogleSignInPut } from '@/client/sdk.gen';
import type { GoogleSettingsOut } from '@/client/types.gen';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { detailFromError } from '@/lib/apiError';
import { copyTextToClipboard } from '@/lib/clipboard';

export function GoogleSignInCard() {
    const [saved, setSaved] = useState<GoogleSettingsOut | null>(null);
    const [clientId, setClientId] = useState('');
    const [busy, setBusy] = useState(false);

    useEffect(() => {
        void googleSettingsApiV1YvosAdminGoogleSignInGet().then((res) => {
            if (!res.data) return;
            setSaved(res.data);
            setClientId(res.data.client_id ?? '');
        });
    }, []);

    if (!saved) return null;

    const save = async (value: string) => {
        setBusy(true);
        const res = await saveGoogleSettingsApiV1YvosAdminGoogleSignInPut({ body: { client_id: value || null } });
        setBusy(false);
        if (res.error || !res.data) {
            toast.error(detailFromError(res.error, 'Could not save.'));
            return;
        }
        setSaved(res.data);
        setClientId(res.data.client_id ?? '');
        toast.success(res.data.client_id ? 'Google sign-in is on' : 'Google sign-in is off');
    };

    return (
        <Card className="mt-6">
            <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                    Google sign-in
                    <Badge variant={saved.client_id ? 'default' : 'secondary'}>{saved.client_id ? 'On' : 'Off'}</Badge>
                </CardTitle>
                <CardDescription>
                    Adds a &quot;Continue with Google&quot; button to the sign-in and sign-up pages of your own platform. White-label customers&apos; addresses use email and password.
                </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
                <div className="space-y-2">
                    <Label htmlFor="google-return">1. At Google, add this as the &quot;Authorized redirect URI&quot;</Label>
                    <div className="flex gap-2">
                        <Input id="google-return" readOnly value={saved.return_address} className="font-mono text-xs" />
                        <Button
                            variant="outline"
                            onClick={() => void copyTextToClipboard(saved.return_address).then(() => toast.success('Copied'))}
                        >
                            Copy
                        </Button>
                    </div>
                </div>
                <form
                    className="space-y-2"
                    onSubmit={(e) => {
                        e.preventDefault();
                        void save(clientId.trim());
                    }}
                >
                    <Label htmlFor="google-client">2. Paste the Client ID that Google gives you</Label>
                    <div className="flex flex-wrap gap-2">
                        <Input
                            id="google-client"
                            className="min-w-0 flex-1 basis-64 font-mono text-xs"
                            placeholder="....apps.googleusercontent.com"
                            value={clientId}
                            onChange={(e) => setClientId(e.target.value)}
                        />
                        <Button type="submit" disabled={busy || !clientId.trim() || clientId.trim() === saved.client_id}>Save</Button>
                        {saved.client_id && <Button type="button" variant="outline" disabled={busy} onClick={() => void save('')}>Turn off</Button>}
                    </div>
                    <p className="text-xs text-muted-foreground">Only the Client ID is needed. Don&apos;t paste the client secret here.</p>
                </form>
            </CardContent>
        </Card>
    );
}

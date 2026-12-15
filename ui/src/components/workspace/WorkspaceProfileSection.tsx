'use client';

import Link from 'next/link';
import { useEffect, useState } from 'react';

import { getProfileApiV1WorkspaceProfileGet } from '@/client/sdk.gen';
import type { WorkspaceProfile } from '@/client/types.gen';
import { Button } from '@/components/ui/button';
import { useAuth } from '@/lib/auth';

import { MONTHLY_MINUTES, PERSONAS, workspaceInitials } from './workspaceOptions';

/** Settings card: shows the workspace profile and links to edit it. */
export function WorkspaceProfileSection() {
    const [profile, setProfile] = useState<WorkspaceProfile | null>(null);
    const [loaded, setLoaded] = useState(false);
    const { user, loading } = useAuth();

    // Wait for sign-in to settle so the request carries the user's token.
    useEffect(() => {
        if (loading || !user) return;
        void getProfileApiV1WorkspaceProfileGet()
            .then((res) => setProfile(res.data?.profile ?? null))
            .catch(() => undefined)
            .finally(() => setLoaded(true));
    }, [loading, user]);

    if (!loaded) return <p className="text-sm text-muted-foreground">Loading…</p>;

    const named = profile && !profile.skipped && profile.name;
    const persona = PERSONAS.find((p) => p.value === profile?.persona)?.title;
    const minutes = MONTHLY_MINUTES.find((m) => m.value === profile?.monthly_minutes)?.label;

    return (
        <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex min-w-0 items-center gap-3">
                <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-cta font-mono text-sm font-semibold text-cta-foreground">
                    {workspaceInitials(named ? (profile?.name ?? '') : '')}
                </div>
                <div className="min-w-0">
                    <p className="truncate text-sm font-medium">{named ? profile?.name : 'Not set up yet'}</p>
                    <p className="truncate text-xs text-muted-foreground">
                        {[persona, minutes, profile?.languages?.join(', ')].filter(Boolean).join(' · ') ||
                            'Name your workspace and tell us how you will use it.'}
                    </p>
                </div>
            </div>
            <Button asChild variant="outline" size="sm">
                <Link href="/workspace/setup?return=/settings">{named ? 'Edit workspace' : 'Set up workspace'}</Link>
            </Button>
        </div>
    );
}

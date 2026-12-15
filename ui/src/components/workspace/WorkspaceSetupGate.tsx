'use client';

import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useRef } from 'react';

import { getProfileApiV1WorkspaceProfileGet } from '@/client/sdk.gen';
import { useAuth } from '@/lib/auth';

/**
 * Sends a brand-new workspace to the one-time "Create your workspace" screen.
 * The server decides (needs_setup is true only for workspaces created after
 * this feature shipped, with no agents, never set up or skipped). Any error
 * leaves the user where they are, so existing flows never change.
 */
export function WorkspaceSetupGate() {
    const { user, loading } = useAuth();
    const router = useRouter();
    const pathname = usePathname();
    const checked = useRef(false);

    useEffect(() => {
        if (loading || !user || checked.current) return;
        if (pathname.startsWith('/workspace/setup') || pathname.startsWith('/superadmin') || pathname.startsWith('/impersonate')) return;
        checked.current = true;
        void getProfileApiV1WorkspaceProfileGet()
            .then((res) => {
                if (res.data?.needs_setup) router.replace('/workspace/setup');
            })
            .catch(() => undefined);
    }, [loading, user, pathname, router]);

    return null;
}

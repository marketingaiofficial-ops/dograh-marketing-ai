'use client';

/**
 * YourVoiceOS (fork add-on): customers run on the platform's own keys or on
 * theirs, so the screens that offer to open a separate models account and buy
 * credits for it are for platform admins only. A workspace that already has
 * such an account keeps seeing it.
 *
 * Without the provider the offer shows, as it does upstream. With it, the
 * offer stays hidden until the person is known to be a platform admin.
 */

import { createContext, type ReactNode, useContext, useEffect, useState } from 'react';

import { getAuthUserApiV1UserAuthUserGet } from '@/client/sdk.gen';
import { useAuth } from '@/lib/auth';

const ModelAccountOffer = createContext(true);

export function ModelAccountOfferProvider({ children }: { children: ReactNode }) {
    const { user, loading } = useAuth();
    const userId = loading || !user ? null : String(user.id);
    const [adminId, setAdminId] = useState<string | null>(null);

    useEffect(() => {
        if (!userId) return;
        let live = true;
        getAuthUserApiV1UserAuthUserGet()
            .then((res) => live && setAdminId(res.data?.is_superuser ? userId : null))
            .catch(() => live && setAdminId(null));
        return () => {
            live = false;
        };
    }, [userId]);

    return <ModelAccountOffer.Provider value={userId !== null && adminId === userId}>{children}</ModelAccountOffer.Provider>;
}

/** Whether to offer connecting a models account that sells its own credits. */
export function useOffersModelAccount(): boolean {
    return useContext(ModelAccountOffer);
}

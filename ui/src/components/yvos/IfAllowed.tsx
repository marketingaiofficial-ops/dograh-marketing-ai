'use client';

/**
 * YourVoiceOS (fork add-on): show children only when the signed-in person's
 * role allows the action. Display only: the API still refuses the action
 * for anyone without the permission.
 *
 * Hidden until access has loaded, so a Member never sees a button flash in.
 */

import type { ReactNode } from 'react';

import { useAccess } from '@/context/AccessContext';
import type { Permission } from '@/lib/access/permissions';

export function IfAllowed({ permission, children }: { permission: Permission; children: ReactNode }) {
    const { can, ready } = useAccess();
    if (!ready || !can(permission)) return null;
    return <>{children}</>;
}

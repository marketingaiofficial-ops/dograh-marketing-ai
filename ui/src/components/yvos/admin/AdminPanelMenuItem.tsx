'use client';

// YourVoiceOS (fork, add-only): the way into the admin panel from the
// dashboard's profile menu. Shows up only for platform admins.

import { ShieldCheck } from 'lucide-react';
import Link from 'next/link';
import { useEffect, useState } from 'react';

import { getAuthUserApiV1UserAuthUserGet } from '@/client/sdk.gen';
import { DropdownMenuItem, DropdownMenuSeparator } from '@/components/ui/dropdown-menu';
import { onCustomerAddress } from '@/components/yvos/ourDomain';

export function AdminPanelMenuItem({ onClick }: { onClick?: () => void }) {
    const [allowed, setAllowed] = useState(false);

    useEffect(() => {
        if (onCustomerAddress()) return;
        let live = true;
        getAuthUserApiV1UserAuthUserGet()
            .then((res) => live && setAllowed(!!res.data?.is_superuser))
            .catch(() => undefined);
        return () => {
            live = false;
        };
    }, []);

    if (!allowed) return null;
    return (
        <>
            <DropdownMenuSeparator />
            <DropdownMenuItem asChild className="cursor-pointer">
                <Link href="/admin" onClick={onClick}>
                    <ShieldCheck className="mr-2 h-4 w-4" />
                    Admin panel
                </Link>
            </DropdownMenuItem>
        </>
    );
}

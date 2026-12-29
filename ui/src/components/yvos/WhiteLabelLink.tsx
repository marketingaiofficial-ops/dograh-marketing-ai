'use client';

import Link from 'next/link';

import { Button } from '@/components/ui/button';
import { Card, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { useAccess } from '@/context/AccessContext';
import { Perm } from '@/lib/access/permissions';

import { useBrand } from './BrandingContext';

/** Settings card that leads to the White label page, for workspaces that have it. */
export function WhiteLabelLink() {
    const { brand } = useBrand();
    const { can } = useAccess();
    if (!brand?.white_label_enabled || !can(Perm.ORG_MANAGE)) return null;
    return (
        <Card>
            <CardHeader className="flex flex-col items-start justify-between gap-4 space-y-0 sm:flex-row">
                <div>
                    <CardTitle>White label</CardTitle>
                    <CardDescription>Your own name, logo, colour, links and domain.</CardDescription>
                </div>
                <Button variant="outline" asChild><Link href="/white-label">Open White label</Link></Button>
            </CardHeader>
        </Card>
    );
}

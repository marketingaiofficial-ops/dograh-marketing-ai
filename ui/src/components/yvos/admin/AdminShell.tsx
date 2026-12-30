'use client';

/**
 * YourVoiceOS (fork add-on): the platform admin panel's own frame, separate
 * from the customer dashboard. Only platform admins (superusers) get in; the
 * API checks this on every admin route as well.
 */

import { Activity, ArrowLeft, Building2, History, IndianRupee, LayoutDashboard, Paintbrush, PhoneCall, Tags, Users } from 'lucide-react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { type ReactNode, useEffect, useState } from 'react';

import { getAuthUserApiV1UserAuthUserGet } from '@/client/sdk.gen';
import { Button } from '@/components/ui/button';
import { useAuth } from '@/lib/auth';
import { cn } from '@/lib/utils';

const NAV = [
    { href: '/admin', label: 'Overview', icon: LayoutDashboard, exact: true },
    { href: '/admin/customers', label: 'Customers', icon: Building2 },
    { href: '/admin/white-label', label: 'Whitelabel', icon: Paintbrush },
    { href: '/admin/plans', label: 'Plans', icon: Tags },
    { href: '/admin/profit', label: 'Profit', icon: IndianRupee },
    { href: '/admin/users', label: 'Users', icon: Users },
    { href: '/admin/calls', label: 'Calls', icon: PhoneCall },
    { href: '/admin/activity', label: 'Activity', icon: History },
    { href: '/admin/system', label: 'System', icon: Activity },
];

export function AdminShell({ children }: { children: ReactNode }) {
    const pathname = usePathname();
    const { user, loading, redirectToLogin } = useAuth();
    const [allowed, setAllowed] = useState<boolean | null>(null);

    useEffect(() => {
        if (loading) return;
        if (!user) {
            redirectToLogin?.();
            return;
        }
        void getAuthUserApiV1UserAuthUserGet()
            .then((res) => setAllowed(!!res.data?.is_superuser))
            .catch(() => setAllowed(false));
    }, [loading, user, redirectToLogin]);

    if (allowed === null) {
        return <div className="p-8 text-sm text-muted-foreground">Loading admin panel…</div>;
    }
    if (!allowed) {
        return (
            <div className="mx-auto max-w-md space-y-4 p-10 text-center">
                <h1 className="text-xl font-semibold">Platform admins only</h1>
                <p className="text-sm text-muted-foreground">This panel manages every workspace on the platform.</p>
                <Button asChild variant="outline"><Link href="/">Back to the dashboard</Link></Button>
            </div>
        );
    }

    return (
        <div className="flex min-h-screen w-full">
            <aside className="sticky top-0 hidden h-screen w-56 shrink-0 flex-col border-r border-border/70 bg-sidebar px-3 py-4 md:flex">
                <div className="px-2 pb-5">
                    <p className="font-mono text-xs uppercase tracking-[0.2em] text-muted-foreground">YourVoiceOS</p>
                    <p className="text-base font-semibold">Admin panel</p>
                </div>
                <nav className="flex flex-1 flex-col gap-1">
                    {NAV.map(({ href, label, icon: Icon, exact }) => {
                        const active = exact ? pathname === href : pathname.startsWith(href);
                        return (
                            <Link
                                key={href}
                                href={href}
                                className={cn(
                                    'flex items-center gap-2 rounded-md px-2 py-2 text-sm',
                                    active ? 'bg-accent font-medium text-foreground' : 'text-muted-foreground hover:bg-accent/60 hover:text-foreground',
                                )}
                            >
                                <Icon className="h-4 w-4" />
                                {label}
                            </Link>
                        );
                    })}
                </nav>
                <Link href="/" className="flex items-center gap-2 rounded-md px-2 py-2 text-sm text-muted-foreground hover:text-foreground">
                    <ArrowLeft className="h-4 w-4" /> Back to dashboard
                </Link>
            </aside>
            <div className="min-w-0 flex-1">
                <nav className="flex gap-1 overflow-x-auto border-b border-border/70 px-3 py-2 md:hidden">
                    <Link href="/" aria-label="Back to dashboard" className="flex items-center rounded px-2 py-1 text-muted-foreground"><ArrowLeft className="h-4 w-4" /></Link>
                    {NAV.map(({ href, label, exact }) => {
                        const active = exact ? pathname === href : pathname.startsWith(href);
                        return (
                            <Link
                                key={href}
                                href={href}
                                className={cn('whitespace-nowrap rounded px-2 py-1 text-sm', active ? 'bg-accent font-medium' : 'text-muted-foreground')}
                            >
                                {label}
                            </Link>
                        );
                    })}
                </nav>
                {children}
            </div>
        </div>
    );
}

export function AdminPage({ title, description, actions, children }: {
    title: string;
    description?: string;
    actions?: ReactNode;
    children: ReactNode;
}) {
    return (
        <div>
            <div className="flex flex-wrap items-end justify-between gap-4 border-b border-border/70 px-4 pb-5 pt-7 md:px-8">
                <div>
                    <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-muted-foreground">platform admin</p>
                    <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
                    {description && <p className="mt-1 text-sm text-muted-foreground">{description}</p>}
                </div>
                {actions}
            </div>
            <div className="px-4 py-6 md:px-8">{children}</div>
        </div>
    );
}

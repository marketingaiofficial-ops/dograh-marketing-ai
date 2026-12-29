'use client';

import { RefreshCw } from 'lucide-react';
import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';

import { adminOverviewApiV1YvosAdminOverviewGet } from '@/client/sdk.gen';
import type { PlatformOverviewOut } from '@/client/types.gen';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { AdminPage } from '@/components/yvos/admin/AdminShell';
import { minutesFromSeconds, rupees } from '@/components/yvos/format';
import { detailFromError } from '@/lib/apiError';
import { getLocalTimezone } from '@/lib/dateTime';

export default function AdminOverviewPage() {
    const [data, setData] = useState<PlatformOverviewOut | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [loading, setLoading] = useState(true);

    const load = useCallback(async () => {
        setLoading(true);
        const res = await adminOverviewApiV1YvosAdminOverviewGet({ query: { timezone: getLocalTimezone() } });
        if (res.error) setError(detailFromError(res.error, 'Could not load the overview.'));
        else {
            setError(null);
            setData(res.data ?? null);
        }
        setLoading(false);
    }, []);

    useEffect(() => {
        void load();
    }, [load]);

    return (
        <AdminPage
            title="Overview"
            description="The whole platform at a glance: every workspace, user and call."
            actions={
                <Button variant="outline" size="icon" aria-label="Refresh" onClick={() => void load()}>
                    <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
                </Button>
            }
        >
            {error && <p className="text-sm text-destructive">{error}</p>}
            {data && (
                <div className="space-y-6">
                    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                        <Stat label="Live calls now" value={data.live_calls == null ? '–' : String(data.live_calls)} />
                        <Stat label="Workspaces" value={String(data.workspaces)} note={`+${data.new_workspaces_this_month} this month`} href="/admin/customers" />
                        <Stat label="Users" value={String(data.users)} note={`+${data.new_users_this_month} this month`} href="/admin/users" />
                        <Stat label="Suspended" value={String(data.suspended)} note="calls blocked by you" href="/admin/customers?show=suspended" />
                    </div>
                    <div className="grid gap-4 sm:grid-cols-3">
                        <Stat label="Calls today" href="/admin/calls" value={String(data.calls_today.calls)} note={minutesFromSeconds(Math.round(data.calls_today.seconds))} />
                        <Stat label="Calls last 7 days" value={String(data.calls_week.calls)} note={minutesFromSeconds(Math.round(data.calls_week.seconds))} />
                        <Stat label="Calls this month" value={String(data.calls_month.calls)} note={minutesFromSeconds(Math.round(data.calls_month.seconds))} />
                    </div>

                    <Card>
                        <CardHeader>
                            <CardTitle>Calls per day</CardTitle>
                            <CardDescription>Last {data.daily.length} days, all workspaces. Text chats are not counted.</CardDescription>
                        </CardHeader>
                        <CardContent>
                            <DailyBars daily={data.daily} />
                        </CardContent>
                    </Card>

                    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                        <Stat label="Billing on" href="/admin/customers?show=billing" value={String(data.billing_enabled)} note={`${data.paused} paused · ${data.low_balance} low balance`} />
                        <Stat label="Wallet balances" value={rupees(data.wallet_total_paise)} />
                        <Stat label="Top-ups this month" value={rupees(data.topups_this_month_paise)} note={`Invoiced ${rupees(data.invoiced_this_month_paise)}`} />
                        <Stat label="Charged for calls" value={rupees(data.charged_this_month_paise)} note="this month" />
                    </div>
                </div>
            )}
        </AdminPage>
    );
}

function Stat({ label, value, note, href }: { label: string; value: string; note?: string; href?: string }) {
    const body = (
        <Card className={href ? 'transition-colors hover:bg-accent/40' : undefined}>
            <CardHeader className="pb-3">
                <CardDescription>{label}</CardDescription>
                <CardTitle className="text-2xl">{value}</CardTitle>
                {note && <p className="text-xs text-muted-foreground">{note}</p>}
            </CardHeader>
        </Card>
    );
    return href ? <Link href={href}>{body}</Link> : body;
}

function DailyBars({ daily }: { daily: PlatformOverviewOut['daily'] }) {
    const max = Math.max(1, ...daily.map((d) => d.calls));
    if (daily.every((d) => d.calls === 0)) {
        return <p className="text-sm text-muted-foreground">No calls in this period.</p>;
    }
    return (
        <div className="flex h-40 items-end gap-1" role="img" aria-label="Calls per day">
            {daily.map((d) => (
                <div key={d.day} className="group relative flex h-full flex-1 flex-col justify-end">
                    <div
                        className="w-full rounded-t bg-primary/80"
                        style={{ height: `${Math.max(d.calls ? 4 : 0, (d.calls / max) * 100)}%` }}
                        title={`${d.day}: ${d.calls} calls, ${minutesFromSeconds(Math.round(d.seconds))}`}
                    />
                </div>
            ))}
        </div>
    );
}

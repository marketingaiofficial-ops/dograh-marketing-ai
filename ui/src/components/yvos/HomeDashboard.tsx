'use client';

/**
 * YourVoiceOS (fork add-on): the numbers on the home page. The last 7 days of
 * calls, minutes left, live calls and the newest calls, or the first steps
 * for a workspace that has not finished setting up.
 */

import { Check, Circle, RefreshCw } from 'lucide-react';
import Link from 'next/link';
import { type ReactNode, useCallback, useEffect, useRef, useState } from 'react';

import { CallsOverTime } from '@/app/analytics/components/Charts';
import { presetRange } from '@/app/analytics/components/Filters';
import { delta, fmtDuration, fmtNumber } from '@/app/analytics/components/format';
import { VIZ_STYLE } from '@/app/analytics/components/vizTheme';
import {
    getBillingAccountApiV1YvosBillingAccountGet,
    getOrganizationConcurrentCallsApiV1OrganizationsConcurrentCallsGet,
    getUsageHistoryApiV1OrganizationsUsageRunsGet,
    getWorkflowCountApiV1WorkflowCountGet,
    listTelephonyConfigurationsApiV1OrganizationsTelephonyConfigsGet,
} from '@/client/sdk.gen';
import type { BillingAccountOut, WorkflowRunUsageResponse } from '@/client/types.gen';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import { useAccess } from '@/context/AccessContext';
import { useOrganizationTimezone } from '@/hooks/useOrganizationTimezone';
import { Perm } from '@/lib/access/permissions';
import { type AnalyticsReport, fetchAnalyticsReport } from '@/lib/analyticsApi';
import { useAuth } from '@/lib/auth';
import { cn } from '@/lib/utils';

import { rupees } from './format';

const RECENT = 6;

/** Each part is undefined while loading and null when it could not be loaded. */
type Home = {
    report?: AnalyticsReport | null;
    live?: number | null;
    runs?: { items: WorkflowRunUsageResponse[]; total: number } | null;
    agents?: number | null;
    phone?: boolean | null;
    wallet?: BillingAccountOut | null;
};

type Reply<T> = { data?: T; error?: unknown };
/** One failing part must not take the rest of the page with it. */
async function part<T, R>(ask: Promise<Reply<T>>, pick: (data: T) => R): Promise<R | null> {
    try {
        const res = await ask;
        return res.error || res.data === undefined ? null : pick(res.data);
    } catch {
        return null;
    }
}

export function HomeDashboard() {
    const { user, loading: authLoading } = useAuth();
    const { ready, can } = useAccess();
    const timezone = useOrganizationTimezone();
    const [home, setHome] = useState<Home>({});
    const [loading, setLoading] = useState(true);
    const latest = useRef(0);

    const seesCalls = can(Perm.CALLS_READ);
    const seesBilling = can(Perm.BILLING_READ);
    const seesAgents = can(Perm.WORKFLOWS_READ);
    const seesSettings = can(Perm.SETTINGS_READ);
    const signedIn = !authLoading && !!user && ready;

    const load = useCallback(async () => {
        const turn = ++latest.current;
        const show = <K extends keyof Home>(key: K) => (value: Home[K]) => {
            if (turn === latest.current) setHome((h) => ({ ...h, [key]: value }));
        };
        setLoading(true);
        const range = presetRange('7d', timezone)!;
        const none = Promise.resolve(null);
        await Promise.all([
            (seesCalls
                ? fetchAnalyticsReport({
                    ...range,
                    timezone,
                    scope: 'calls',
                    bucket: 'day',
                    compare: true,
                    successMode: 'auto',
                    successValues: [],
                    successField: '',
                    successMinSeconds: 30,
                }).catch(() => null)
                : none).then(show('report')),
            (seesCalls ? part(getOrganizationConcurrentCallsApiV1OrganizationsConcurrentCallsGet(), (d) => d.active_calls) : none).then(show('live')),
            (seesCalls
                ? part(getUsageHistoryApiV1OrganizationsUsageRunsGet({ query: { limit: RECENT } }), (d) => ({ items: d.runs, total: d.total_count }))
                : none).then(show('runs')),
            (seesAgents ? part(getWorkflowCountApiV1WorkflowCountGet(), (d) => d.active) : none).then(show('agents')),
            (seesSettings
                ? part(listTelephonyConfigurationsApiV1OrganizationsTelephonyConfigsGet(), (d) => d.configurations.some((c) => (c.phone_number_count ?? 0) > 0))
                : none).then(show('phone')),
            (seesBilling ? part(getBillingAccountApiV1YvosBillingAccountGet(), (d) => d) : none).then(show('wallet')),
        ]);
        if (turn === latest.current) setLoading(false);
    }, [timezone, seesCalls, seesBilling, seesAgents, seesSettings]);

    useEffect(() => {
        if (signedIn) void load();
    }, [signedIn, load]);

    const { report, runs, wallet } = home;
    const quiet = report?.kpis.total_calls === 0;

    return (
        <div className="viz-root space-y-6">
            <style>{VIZ_STYLE}</style>
            {wallet?.enabled && wallet.paused && (
                <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-destructive/50 bg-destructive/5 px-4 py-3 text-sm">
                    <span>Your wallet is empty, so new calls are paused.</span>
                    <Button asChild size="sm"><Link href="/billing">Add money</Link></Button>
                </div>
            )}
            <FirstSteps home={home} canBuild={can(Perm.WORKFLOWS_WRITE)} canConnect={can(Perm.TELEPHONY_MANAGE)} />
            {seesCalls && (
                <>
                    <div className="flex items-center justify-between">
                        <h2 className="text-lg font-semibold">Last 7 days</h2>
                        <Button variant="outline" size="icon" className="h-8 w-8" aria-label="Refresh" onClick={() => void load()}>
                            <RefreshCw className={cn('h-4 w-4', loading && 'animate-spin')} />
                        </Button>
                    </div>
                    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
                        <Tile label="Calls" loading={report === undefined} value={report ? fmtNumber(report.kpis.total_calls) : null}>
                            <Change now={report?.kpis.total_calls} before={report?.previous?.total_calls} />
                        </Tile>
                        <Tile label="Minutes" loading={report === undefined} value={report ? fmtNumber(report.kpis.total_minutes, 1) : null}>
                            <Change now={report?.kpis.total_minutes} before={report?.previous?.total_minutes} />
                        </Tile>
                        <Tile label="Live calls now" loading={home.live === undefined} value={home.live == null ? null : String(home.live)} />
                        {wallet?.enabled ? (
                            <Tile label="Wallet balance" value={rupees(wallet.balance_paise)}>
                                {minutesLeft(wallet) ?? <Link className="hover:underline" href="/billing">Add money</Link>}
                            </Tile>
                        ) : (
                            <Tile label="Average call" loading={report === undefined || (seesBilling && wallet === undefined)} value={report ? fmtDuration(report.kpis.avg_duration_seconds) : null} />
                        )}
                    </div>
                    <div className="grid gap-4 lg:grid-cols-2">
                        <Panel title="Calls per day" link={{ href: '/analytics', text: 'Analytics' }}>
                            {report === undefined ? <Skeleton className="h-64" />
                                : report === null ? <Failed />
                                    : quiet ? <Empty>No calls in the last 7 days.</Empty>
                                        : <CallsOverTime data={report.timeseries} bucket="day" />}
                        </Panel>
                        <Panel title="Recent calls and chats" link={{ href: '/usage', text: 'Call logs' }}>
                            {runs === undefined ? <Skeleton className="h-64" />
                                : runs === null ? <Failed />
                                    : runs.items.length === 0 ? <Empty>Calls and test chats show up here.</Empty>
                                        : <RecentRuns runs={runs.items} timezone={timezone} />}
                        </Panel>
                    </div>
                </>
            )}
        </div>
    );
}

/** What the balance buys at this plan's price, for example "about 120 min left". */
function minutesLeft(wallet: BillingAccountOut): string | null {
    const price = wallet.plan?.price_per_minute_paise ?? 0;
    const balance = wallet.balance_paise ?? 0;
    return price > 0 && balance > 0 ? `About ${fmtNumber(Math.floor(balance / price))} min left` : null;
}

function Change({ now, before }: { now?: number; before?: number }) {
    const change = delta(now, before, false);
    if (!change || before === undefined || (now === 0 && before === 0)) return null;
    return <>{change.text === 'new' ? 'None the week before' : `${change.text} on the week before`}</>;
}

function Tile({ label, value, loading, children }: { label: string; value: string | null; loading?: boolean; children?: ReactNode }) {
    return (
        <Card className="py-0">
            <CardContent className="p-4">
                <p className="text-xs font-medium text-muted-foreground">{label}</p>
                {loading ? <Skeleton className="mt-2 h-7 w-16" /> : <p className="mt-1 text-2xl font-semibold tracking-tight">{value ?? '–'}</p>}
                <p className="mt-1 min-h-4 text-xs text-muted-foreground">{children}</p>
            </CardContent>
        </Card>
    );
}

function Panel({ title, link, children }: { title: string; link: { href: string; text: string }; children: ReactNode }) {
    return (
        <Card className="min-w-0">
            <CardHeader className="flex flex-row items-center justify-between space-y-0">
                <CardTitle className="text-base">{title}</CardTitle>
                <Link href={link.href} className="text-sm text-primary underline-offset-4 hover:underline">{link.text}</Link>
            </CardHeader>
            <CardContent>{children}</CardContent>
        </Card>
    );
}

const Empty = ({ children }: { children: ReactNode }) => <p className="py-20 text-center text-sm text-muted-foreground">{children}</p>;
const Failed = () => <Empty>Could not load this. Press refresh to try again.</Empty>;

function kind(run: WorkflowRunUsageResponse): string {
    if (run.mode === 'textchat' || run.mode === 'chat') return 'Text chat';
    if (run.mode === 'webrtc' || run.mode === 'smallwebrtc') return 'Web call';
    return run.call_type === 'inbound' ? 'Incoming call' : 'Outgoing call';
}

function RecentRuns({ runs, timezone }: { runs: WorkflowRunUsageResponse[]; timezone: string }) {
    return (
        <ul className="divide-y">
            {runs.map((run) => {
                const number = run.call_type === 'inbound' ? run.caller_number : run.called_number;
                return (
                    <li key={run.id} className="flex items-center justify-between gap-3 py-2.5 first:pt-0 last:pb-0">
                        <div className="min-w-0">
                            <Link className="block truncate text-sm font-medium hover:underline" href={`/workflow/${run.workflow_id}/run/${run.id}`}>
                                {run.workflow_name || run.name}
                            </Link>
                            <p className="truncate text-xs text-muted-foreground">{[kind(run), number].filter(Boolean).join(' · ')}</p>
                        </div>
                        <div className="shrink-0 text-right">
                            <p className="whitespace-nowrap text-sm">
                                {new Date(run.created_at).toLocaleString('en-IN', { timeZone: timezone, day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}
                            </p>
                            <p className="text-xs text-muted-foreground">{fmtDuration(run.call_duration_seconds)}</p>
                        </div>
                    </li>
                );
            })}
        </ul>
    );
}

/** Shown until an agent exists, was tried once, and can take phone calls. */
function FirstSteps({ home, canBuild, canConnect }: { home: Home; canBuild: boolean; canConnect: boolean }) {
    const { agents, runs, phone } = home;
    // Unknown is not the same as undone: stay quiet unless every part loaded.
    if (!canBuild || agents == null || runs == null || phone == null) return null;
    const steps = [
        { done: agents > 0, title: 'Create your first agent', help: 'Start from a template, or describe what you need.', href: '/workflow', button: 'Create agent' },
        { done: runs.total > 0, title: 'Try it', help: 'Open the agent and talk to it in your browser.', href: '/workflow', button: 'Open agents' },
        ...(canConnect
            ? [{ done: phone, title: 'Connect a phone number', help: 'So the agent can make and answer real calls.', href: '/telephony-configurations', button: 'Connect' }]
            : []),
    ];
    if (steps.every((s) => s.done)) return null;
    const next = steps.findIndex((s) => !s.done);
    return (
        <Card>
            <CardHeader className="flex flex-row items-center justify-between space-y-0">
                <CardTitle className="text-base">Get started</CardTitle>
                <Badge variant="secondary">{steps.filter((s) => s.done).length} of {steps.length} done</Badge>
            </CardHeader>
            <CardContent>
                <ol className="divide-y">
                    {steps.map((step, i) => (
                        <li key={step.title} className="flex flex-wrap items-center gap-3 py-3 first:pt-0 last:pb-0">
                            {step.done
                                ? <Check className="h-5 w-5 shrink-0 text-emerald-600 dark:text-emerald-400" aria-label="Done" />
                                : <Circle className="h-5 w-5 shrink-0 text-muted-foreground" aria-label="To do" />}
                            <div className="min-w-0 flex-1">
                                <p className={cn('font-medium', step.done && 'text-muted-foreground')}>{step.title}</p>
                                {!step.done && <p className="text-sm text-muted-foreground">{step.help}</p>}
                            </div>
                            {!step.done && <Button asChild size="sm" variant={i === next ? 'default' : 'outline'}><Link href={step.href}>{step.button}</Link></Button>}
                        </li>
                    ))}
                </ol>
            </CardContent>
        </Card>
    );
}

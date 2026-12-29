'use client';

import { ArrowLeft, RefreshCw } from 'lucide-react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { useCallback, useEffect, useState } from 'react';
import { toast } from 'sonner';

import {
    adminCallsApiV1YvosAdminCallsGet,
    adminCustomerInvoicesApiV1YvosAdminCustomersOrganizationIdInvoicesGet,
    adminCustomerLedgerApiV1YvosAdminCustomersOrganizationIdLedgerGet,
    adminInvoiceHtmlApiV1YvosAdminInvoicesInvoiceIdGet,
    adminListCustomersApiV1YvosAdminCustomersGet,
    adminListPlansApiV1YvosAdminPlansGet,
    adminSetWhiteLabelApiV1YvosAdminCustomersOrganizationIdWhiteLabelPut,
    adminSuspendWorkspaceApiV1YvosAdminCustomersOrganizationIdSuspendPost,
    adminUnsuspendWorkspaceApiV1YvosAdminCustomersOrganizationIdUnsuspendPost,
    adminWorkspaceDetailApiV1YvosAdminCustomersOrganizationIdGet,
} from '@/client/sdk.gen';
import type { CustomerOut, InvoiceOut, LedgerEntryOut, PlanOut, PlatformCallOut, WorkspaceDetailOut } from '@/client/types.gen';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Textarea } from '@/components/ui/textarea';
import { AddCustomerDialog } from '@/components/yvos/admin/AddCustomerDialog';
import { AdminCallsTable } from '@/components/yvos/admin/AdminCallsTable';
import { AdminPage } from '@/components/yvos/admin/AdminShell';
import { type CustomerAction, CustomerActionDialog } from '@/components/yvos/admin/CustomersPanel';
import { CustomerTermsCard } from '@/components/yvos/admin/CustomerTermsCard';
import { LoginAsButton } from '@/components/yvos/admin/LoginAsButton';
import { Pager } from '@/components/yvos/admin/Pager';
import { PlatformKeysCard } from '@/components/yvos/admin/PlatformKeysCard';
import { KIND_LABELS, minutesFromSeconds, openHtmlInNewTab, perMinute, rupees } from '@/components/yvos/format';
import { roleLabel } from '@/lib/access/permissions';
import { detailFromError } from '@/lib/apiError';
import { getLocalTimezone } from '@/lib/dateTime';

const LEDGER_PAGE = 10;
const MEMBERS_SHOWN = 10;

export default function AdminWorkspacePage() {
    const params = useParams<{ id: string }>();
    const orgId = Number(params?.id);
    const [detail, setDetail] = useState<WorkspaceDetailOut | null>(null);
    const [customer, setCustomer] = useState<CustomerOut | null>(null);
    const [plans, setPlans] = useState<PlanOut[]>([]);
    const [ledger, setLedger] = useState<LedgerEntryOut[]>([]);
    const [ledgerTotal, setLedgerTotal] = useState(0);
    const [ledgerOffset, setLedgerOffset] = useState(0);
    const [calls, setCalls] = useState<PlatformCallOut[]>([]);
    const [allMembers, setAllMembers] = useState(false);
    const [invoices, setInvoices] = useState<InvoiceOut[]>([]);
    const [error, setError] = useState<string | null>(null);
    const [loading, setLoading] = useState(true);
    const [action, setAction] = useState<CustomerAction>(null);
    const [suspendOpen, setSuspendOpen] = useState(false);
    const [inviteOpen, setInviteOpen] = useState(false);

    const load = useCallback(async () => {
        if (!Number.isFinite(orgId)) return;
        setLoading(true);
        const path = { organization_id: orgId };
        const timezone = getLocalTimezone();
        const [d, c, p, r, i] = await Promise.all([
            adminWorkspaceDetailApiV1YvosAdminCustomersOrganizationIdGet({ path, query: { timezone } }),
            adminListCustomersApiV1YvosAdminCustomersGet({ query: { timezone } }),
            adminListPlansApiV1YvosAdminPlansGet(),
            adminCallsApiV1YvosAdminCallsGet({ query: { organization_id: orgId, limit: 10 } }),
            adminCustomerInvoicesApiV1YvosAdminCustomersOrganizationIdInvoicesGet({ path }),
        ]);
        if (d.error) {
            setError(detailFromError(d.error, 'Could not load this workspace.'));
        } else {
            setError(null);
            setDetail(d.data ?? null);
        }
        setCustomer((c.data ?? []).find((x) => x.organization_id === orgId) ?? null);
        setPlans(p.data ?? []);
        setCalls(r.data?.calls ?? []);
        setInvoices(i.data ?? []);
        setLoading(false);
    }, [orgId]);

    const loadLedger = useCallback(async () => {
        if (!Number.isFinite(orgId)) return;
        const res = await adminCustomerLedgerApiV1YvosAdminCustomersOrganizationIdLedgerGet({
            path: { organization_id: orgId },
            query: { limit: LEDGER_PAGE, offset: ledgerOffset },
        });
        if (res.error) return;
        setLedger(res.data?.entries ?? []);
        setLedgerTotal(res.data?.total ?? 0);
    }, [orgId, ledgerOffset]);

    useEffect(() => {
        void load();
    }, [load]);

    useEffect(() => {
        void loadLedger();
    }, [loadLedger]);

    const reload = async () => {
        await Promise.all([load(), loadLedger()]);
    };

    const unsuspend = async () => {
        const res = await adminUnsuspendWorkspaceApiV1YvosAdminCustomersOrganizationIdUnsuspendPost({ path: { organization_id: orgId } });
        if (res.error) toast.error(detailFromError(res.error, 'Could not lift the suspension.'));
        else toast.success('Workspace can make calls again.');
        await reload();
    };

    const setWhiteLabel = async (enabled: boolean) => {
        const res = await adminSetWhiteLabelApiV1YvosAdminCustomersOrganizationIdWhiteLabelPut({
            path: { organization_id: orgId },
            body: { enabled },
        });
        if (res.error || !res.data) {
            toast.error(detailFromError(res.error, 'Could not change white-label.'));
            return;
        }
        setDetail(res.data);
        toast.success(enabled ? 'White-label is on. The customer can now set it in Settings.' : 'White-label is off. Their brand is hidden.');
    };

    const openInvoice = async (inv: InvoiceOut) => {
        const res = await adminInvoiceHtmlApiV1YvosAdminInvoicesInvoiceIdGet({ path: { invoice_id: inv.id }, parseAs: 'text' });
        if (res.error || typeof res.data !== 'string') toast.error('Could not open the invoice.');
        else openHtmlInNewTab(res.data);
    };

    const name = detail?.name || `Workspace ${orgId}`;
    const billing = detail?.billing;
    const hasOwner = !!detail?.members.some((m) => m.role === 'owner');
    const inviteExpired = !!detail?.owner_invite_expires_at && new Date(detail.owner_invite_expires_at) < new Date();

    return (
        <AdminPage
            title={name}
            description={detail ? `Workspace #${detail.organization_id}${detail.created_at ? ` · since ${new Date(detail.created_at).toLocaleDateString()}` : ''}` : undefined}
            actions={
                <div className="flex flex-wrap gap-2">
                    <Button variant="ghost" asChild><Link href="/admin/customers"><ArrowLeft className="mr-1 h-4 w-4" />All customers</Link></Button>
                    <Button variant="outline" asChild><Link href={`/admin/activity?customer=${orgId}`}>Activity</Link></Button>
                    <Button variant="outline" size="icon" aria-label="Refresh" onClick={() => void reload()}>
                        <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
                    </Button>
                </div>
            }
        >
            {error && <p className="text-sm text-destructive">{error}</p>}
            {detail && billing && (
                <div className="space-y-6">
                    {detail.suspended ? (
                        <Card className="border-destructive/60">
                            <CardHeader className="flex flex-col items-start justify-between gap-4 space-y-0 sm:flex-row">
                                <div>
                                    <CardTitle className="text-base text-destructive">Suspended: calls are blocked</CardTitle>
                                    <CardDescription>
                                        {detail.suspended_reason || 'No reason given.'}
                                        {detail.suspended_at && ` · since ${new Date(detail.suspended_at).toLocaleString()}`}
                                    </CardDescription>
                                </div>
                                <Button onClick={() => void unsuspend()}>Lift suspension</Button>
                            </CardHeader>
                        </Card>
                    ) : (
                        <div className="flex justify-end">
                            <Button variant="outline" className="text-destructive" onClick={() => setSuspendOpen(true)} disabled={detail.deleted}>
                                Suspend workspace
                            </Button>
                        </div>
                    )}

                    {!hasOwner && !detail.deleted && (
                        <Card>
                            <CardHeader className="flex flex-col items-start justify-between gap-4 space-y-0 sm:flex-row">
                                <div>
                                    <CardTitle className="text-base">{detail.invited_owner_email ? 'Waiting for the owner to join' : 'This workspace has no owner'}</CardTitle>
                                    <CardDescription>
                                        {detail.invited_owner_email
                                            ? `${detail.invited_owner_email} was invited. ${inviteExpired ? 'The link has expired.' : `The link works until ${new Date(detail.owner_invite_expires_at ?? '').toLocaleString()}.`}`
                                            : 'Invite somebody to own and manage it.'}
                                    </CardDescription>
                                </div>
                                <Button size="sm" onClick={() => setInviteOpen(true)}>{detail.invited_owner_email ? 'Make a new link' : 'Invite the owner'}</Button>
                            </CardHeader>
                        </Card>
                    )}

                    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                        <Stat label="Live calls" value={detail.live_calls == null ? '–' : String(detail.live_calls)} />
                        <Stat label="Calls this month" value={String(detail.calls_this_month)} note={`${detail.calls_total} in total`} />
                        <Stat label="Agents" value={String(detail.agents)} note={`${detail.api_keys} API keys`} />
                        <Stat label="Members" value={String(detail.members.length)} />
                    </div>

                    <Card>
                        <CardHeader className="flex flex-col items-start justify-between gap-4 space-y-0 sm:flex-row">
                            <div>
                                <CardTitle>Wallet</CardTitle>
                                <CardDescription>
                                    {billing.enabled
                                        ? `${billing.plan?.name ?? 'No plan'}${billing.plan ? ` · ${perMinute(billing.plan.price_per_minute_paise)}${detail.own_price_paise != null ? ' (own price)' : ''}` : ''}`
                                        : 'Billing is off for this workspace: calls are free and unlimited.'}
                                </CardDescription>
                            </div>
                            {customer && (billing.enabled ? (
                                <div className="flex shrink-0 flex-wrap gap-2">
                                    <Button size="sm" variant="outline" onClick={() => setAction({ kind: 'adjust', customer })}>Add or remove credit</Button>
                                    <Button size="sm" variant="ghost" onClick={() => setAction({ kind: 'plan', customer })}>Change plan</Button>
                                </div>
                            ) : (
                                <Button size="sm" onClick={() => setAction({ kind: 'enable', customer })} disabled={detail.deleted}>Turn on billing</Button>
                            ))}
                        </CardHeader>
                        {billing.enabled && (
                            <CardContent className="space-y-4">
                                <div className="flex flex-wrap items-baseline gap-3">
                                    <span className="text-3xl font-semibold">{rupees(billing.balance_paise)}</span>
                                    {billing.paused && <Badge variant="destructive">Paused: wallet empty</Badge>}
                                    {billing.usage_this_month && (
                                        <span className="text-sm text-muted-foreground">
                                            This month: {billing.usage_this_month.calls} calls · {minutesFromSeconds(billing.usage_this_month.seconds)} · {rupees(billing.usage_this_month.spent_paise)}
                                        </span>
                                    )}
                                </div>
                                <Table>
                                    <TableHeader>
                                        <TableRow>
                                            <TableHead>When</TableHead>
                                            <TableHead>What</TableHead>
                                            <TableHead className="text-right">Amount</TableHead>
                                            <TableHead className="text-right">Balance</TableHead>
                                        </TableRow>
                                    </TableHeader>
                                    <TableBody>
                                        {ledger.map((e) => (
                                            <TableRow key={e.id}>
                                                <TableCell className="text-sm">{e.created_at ? new Date(e.created_at).toLocaleString() : '-'}</TableCell>
                                                <TableCell className="text-sm">{KIND_LABELS[e.kind] ?? e.kind}{e.description && e.description !== KIND_LABELS[e.kind] ? ` · ${e.description}` : ''}</TableCell>
                                                <TableCell className={`text-right text-sm ${e.amount_paise < 0 ? '' : 'text-emerald-700'}`}>{rupees(e.amount_paise)}</TableCell>
                                                <TableCell className="text-right text-sm">{rupees(e.balance_after_paise)}</TableCell>
                                            </TableRow>
                                        ))}
                                        {ledger.length === 0 && (
                                            <TableRow><TableCell colSpan={4} className="text-center text-sm text-muted-foreground">No wallet activity yet.</TableCell></TableRow>
                                        )}
                                    </TableBody>
                                </Table>
                                {ledgerTotal > LEDGER_PAGE && <Pager offset={ledgerOffset} pageSize={LEDGER_PAGE} total={ledgerTotal} onChange={setLedgerOffset} />}
                            </CardContent>
                        )}
                    </Card>

                    <CustomerTermsCard detail={detail} plan={plans.find((p) => p.id === billing.plan?.id)} onSaved={setDetail} />

                    <Card>
                        <CardHeader className="flex flex-col items-start justify-between gap-4 space-y-0 sm:flex-row">
                            <div>
                                <CardTitle>White-label</CardTitle>
                                <CardDescription>
                                    When on, this customer can set their own name, logo, colour and domain in Settings → White-label.
                                    Turning it off hides their brand but keeps what they saved.
                                </CardDescription>
                            </div>
                            <div className="flex items-center gap-2">
                                <Label htmlFor="white-label-switch" className="text-sm">{detail.branding.white_label_enabled ? 'On' : 'Off'}</Label>
                                <Switch
                                    id="white-label-switch"
                                    aria-label="White-label"
                                    checked={!!detail.branding.white_label_enabled}
                                    onCheckedChange={(v) => void setWhiteLabel(v)}
                                    disabled={detail.deleted}
                                />
                            </div>
                        </CardHeader>
                        {(detail.branding.brand_name || detail.branding.logo_url || detail.branding.custom_domain) && (
                            <CardContent className="flex flex-wrap items-center gap-3 text-sm">
                                {detail.branding.logo_url && (
                                    // eslint-disable-next-line @next/next/no-img-element
                                    <img src={detail.branding.logo_url} alt="" className="h-8 w-8 rounded object-contain ring-1 ring-border" />
                                )}
                                <span style={detail.branding.primary_color ? { color: detail.branding.primary_color } : undefined} className="font-medium">
                                    {detail.branding.brand_name || 'No brand name'}
                                </span>
                                {detail.branding.custom_domain && <span className="font-mono text-muted-foreground">{detail.branding.custom_domain}</span>}
                                {detail.branding.support_email && <span className="text-muted-foreground">{detail.branding.support_email}</span>}
                            </CardContent>
                        )}
                    </Card>

                    <PlatformKeysCard orgId={orgId} />

                    <div className="grid gap-6 lg:grid-cols-2">
                        <Card className="min-w-0">
                            <CardHeader className="flex flex-row items-center justify-between space-y-0">
                                <CardTitle>Members</CardTitle>
                                <Link href={`/admin/users?customer=${detail.organization_id}`} className="text-sm text-primary underline-offset-4 hover:underline">All users</Link>
                            </CardHeader>
                            <CardContent>
                                <Table>
                                    <TableBody>
                                        {(allMembers ? detail.members : detail.members.slice(0, MEMBERS_SHOWN)).map((m) => (
                                            <TableRow key={m.user_id}>
                                                <TableCell className="text-sm">{m.email ?? `User ${m.user_id}`}</TableCell>
                                                <TableCell className="text-right text-sm text-muted-foreground">{m.role ? roleLabel(m.role) : '-'}</TableCell>
                                                <TableCell className="w-0 text-right">
                                                    {m.is_superuser ? <Badge className="whitespace-nowrap">Platform admin</Badge> : m.email && m.role !== null && <LoginAsButton userId={m.user_id} email={m.email} />}
                                                </TableCell>
                                            </TableRow>
                                        ))}
                                        {detail.members.length === 0 && (
                                            <TableRow><TableCell className="text-sm text-muted-foreground">No members.</TableCell></TableRow>
                                        )}
                                    </TableBody>
                                </Table>
                                {detail.members.length > MEMBERS_SHOWN && (
                                    <Button size="sm" variant="ghost" className="mt-2" onClick={() => setAllMembers((v) => !v)}>
                                        {allMembers ? 'Show fewer' : `Show all ${detail.members.length}`}
                                    </Button>
                                )}
                            </CardContent>
                        </Card>
                        <Card className="min-w-0">
                            <CardHeader><CardTitle>GST invoices</CardTitle></CardHeader>
                            <CardContent>
                                <Table>
                                    <TableBody>
                                        {invoices.map((inv) => (
                                            <TableRow key={inv.id}>
                                                <TableCell className="text-sm">
                                                    <button type="button" className="font-medium hover:underline" onClick={() => void openInvoice(inv)}>{inv.number}</button>
                                                    <div className="text-xs text-muted-foreground">{inv.issued_at ? new Date(inv.issued_at).toLocaleDateString() : ''}</div>
                                                </TableCell>
                                                <TableCell className="text-right text-sm">{rupees(inv.total_paise)}</TableCell>
                                            </TableRow>
                                        ))}
                                        {invoices.length === 0 && (
                                            <TableRow><TableCell className="text-sm text-muted-foreground">No invoices yet.</TableCell></TableRow>
                                        )}
                                    </TableBody>
                                </Table>
                            </CardContent>
                        </Card>
                    </div>

                    <Card>
                        <CardHeader className="flex flex-row items-start justify-between gap-4 space-y-0">
                            <div>
                                <CardTitle>Recent calls</CardTitle>
                                <CardDescription>The last 10 calls and chats of this workspace.</CardDescription>
                            </div>
                            <Link href={`/admin/calls?customer=${detail.organization_id}`} className="shrink-0 text-sm text-primary underline-offset-4 hover:underline">All calls</Link>
                        </CardHeader>
                        <CardContent>
                            <AdminCallsTable calls={calls} showCustomer={false} />
                        </CardContent>
                    </Card>
                </div>
            )}

            <CustomerActionDialog action={action} plans={plans} onClose={() => setAction(null)} onDone={reload} />
            <AddCustomerDialog
                open={inviteOpen}
                workspace={{ id: orgId, name, email: detail?.invited_owner_email }}
                onClose={() => setInviteOpen(false)}
                onDone={load}
            />
            <SuspendDialog open={suspendOpen} orgId={orgId} name={name} onClose={() => setSuspendOpen(false)} onDone={reload} />
        </AdminPage>
    );
}

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
    return (
        <Card>
            <CardHeader className="pb-3">
                <CardDescription>{label}</CardDescription>
                <CardTitle className="text-2xl">{value}</CardTitle>
                {note && <p className="text-xs text-muted-foreground">{note}</p>}
            </CardHeader>
        </Card>
    );
}

function SuspendDialog({ open, orgId, name, onClose, onDone }: {
    open: boolean;
    orgId: number;
    name: string;
    onClose: () => void;
    onDone: () => Promise<void>;
}) {
    const [reason, setReason] = useState('');
    const [busy, setBusy] = useState(false);

    useEffect(() => {
        if (open) setReason('');
    }, [open]);

    const submit = async () => {
        setBusy(true);
        const res = await adminSuspendWorkspaceApiV1YvosAdminCustomersOrganizationIdSuspendPost({
            path: { organization_id: orgId },
            body: { reason: reason.trim() },
        });
        setBusy(false);
        if (res.error) {
            toast.error(detailFromError(res.error, 'Could not suspend the workspace.'));
            return;
        }
        toast.success('Workspace suspended. New calls are blocked.');
        onClose();
        await onDone();
    };

    return (
        <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
            <DialogContent>
                <DialogHeader>
                    <DialogTitle>Suspend {name}?</DialogTitle>
                    <DialogDescription>
                        New calls from this workspace are blocked until you lift the suspension. Its agents, calls and wallet stay as they are, and members can still sign in.
                    </DialogDescription>
                </DialogHeader>
                <div className="space-y-2">
                    <Label htmlFor="suspend-reason">Reason (only admins see it)</Label>
                    <Textarea id="suspend-reason" value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} placeholder="For example: unpaid invoice, abuse report" />
                </div>
                <DialogFooter>
                    <Button variant="ghost" onClick={onClose}>Cancel</Button>
                    <Button variant="destructive" disabled={busy || !reason.trim()} onClick={() => void submit()}>Suspend</Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

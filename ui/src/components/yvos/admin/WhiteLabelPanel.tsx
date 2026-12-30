'use client';

/**
 * YourVoiceOS (fork add-on): the Whitelabel section of the admin panel. Every
 * customer with white label in one place: brand and domain, users, plan and
 * wallet, invoices. Give it to a customer or take it back here too.
 */

import { Plus, RefreshCw } from 'lucide-react';
import Link from 'next/link';
import { type ReactNode, useCallback, useEffect, useRef, useState } from 'react';
import { toast } from 'sonner';

import {
    adminInvoiceHtmlApiV1YvosAdminInvoicesInvoiceIdGet,
    adminInvoicesApiV1YvosAdminInvoicesGet,
    adminListCustomersApiV1YvosAdminCustomersGet,
    adminListPlansApiV1YvosAdminPlansGet,
    adminSetWhiteLabelApiV1YvosAdminCustomersOrganizationIdWhiteLabelPut,
    adminUsersApiV1YvosAdminUsersGet,
    adminWhiteLabelCustomersApiV1YvosAdminWhiteLabelCustomersGet,
} from '@/client/sdk.gen';
import type { CustomerOut, PlanOut, PlatformInvoicePage, PlatformUserPage, WhiteLabelCustomerOut } from '@/client/types.gen';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { minutesFromSeconds, openHtmlInNewTab, perMinute, rupees } from '@/components/yvos/format';
import { detailFromError } from '@/lib/apiError';
import { getLocalTimezone } from '@/lib/dateTime';

import { AddCustomerDialog } from './AddCustomerDialog';
import { AdminUsersTable } from './AdminUsersTable';
import { type CustomerAction, CustomerActionDialog } from './CustomersPanel';
import { DomainStatus } from './DomainStatus';
import { GiveWhiteLabelDialog } from './GiveWhiteLabelDialog';
import { Pager } from './Pager';

const PAGE = 50;
const nameOf = (c: { name?: string | null; organization_id: number }) => c.name || `Workspace ${c.organization_id}`;

export function WhiteLabelPanel() {
    const [customers, setCustomers] = useState<WhiteLabelCustomerOut[] | null>(null);
    const [everyone, setEveryone] = useState<CustomerOut[]>([]);
    const [plans, setPlans] = useState<PlanOut[]>([]);
    const [error, setError] = useState<string | null>(null);
    const [loading, setLoading] = useState(true);
    const [only, setOnly] = useState('');
    const [version, setVersion] = useState(0);
    const [giving, setGiving] = useState(false);
    const [adding, setAdding] = useState(false);
    const [saving, setSaving] = useState<number | null>(null);
    const [removing, setRemoving] = useState<WhiteLabelCustomerOut | null>(null);
    const [action, setAction] = useState<CustomerAction>(null);

    const load = useCallback(async () => {
        setLoading(true);
        const query = { timezone: getLocalTimezone() };
        const [mine, all, p] = await Promise.all([
            adminWhiteLabelCustomersApiV1YvosAdminWhiteLabelCustomersGet({ query }),
            adminListCustomersApiV1YvosAdminCustomersGet({ query }),
            adminListPlansApiV1YvosAdminPlansGet(),
        ]);
        const failed = mine.error ?? all.error ?? p.error;
        setError(failed ? detailFromError(failed, 'Could not load white-label customers.') : null);
        if (mine.data) {
            const now = mine.data;
            setCustomers(now);
            // The chosen customer may have lost white label.
            setOnly((id) => (now.some((c) => String(c.organization_id) === id) ? id : ''));
        }
        if (all.data) setEveryone(all.data);
        if (p.data) setPlans(p.data);
        setVersion((v) => v + 1);
        setLoading(false);
    }, []);

    useEffect(() => {
        void load();
    }, [load]);

    const setWhiteLabel = async (id: number, name: string, enabled: boolean) => {
        setSaving(id);
        const res = await adminSetWhiteLabelApiV1YvosAdminCustomersOrganizationIdWhiteLabelPut({
            path: { organization_id: id },
            body: { enabled },
        });
        setSaving(null);
        if (res.error) {
            toast.error(detailFromError(res.error, 'Could not change white label.'));
            return;
        }
        toast.success(enabled
            ? `${name} has white label now. They set their brand on the White label page in their menu.`
            : `White label is removed from ${name}. Their brand is hidden but kept.`);
        setGiving(false);
        setRemoving(null);
        await load();
    };

    const list = customers ?? [];
    const shown = only ? list.filter((c) => String(c.organization_id) === only) : list;
    const sum = (value: (c: WhiteLabelCustomerOut) => number | null | undefined) => list.reduce((total, c) => total + (value(c) ?? 0), 0);

    return (
        <>
            <div className="mb-4 flex flex-wrap justify-between gap-2">
                <select
                    aria-label="Customer"
                    value={only}
                    onChange={(e) => setOnly(e.target.value)}
                    className="h-9 max-w-full rounded-md border border-input bg-background px-3 text-sm"
                >
                    <option value="">All white-label customers ({list.length})</option>
                    {list.map((c) => <option key={c.organization_id} value={String(c.organization_id)}>{nameOf(c)}</option>)}
                </select>
                <div className="flex gap-2">
                    <Button onClick={() => setGiving(true)}><Plus className="mr-1 h-4 w-4" />Give white label</Button>
                    <Button variant="outline" size="icon" aria-label="Refresh" onClick={() => void load()}>
                        <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
                    </Button>
                </div>
            </div>
            {error && <p role="alert" className="mb-4 text-sm text-destructive">{error}</p>}
            {customers && (
                <div className="space-y-6">
                    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                        <Stat label="White-label customers" value={String(list.length)} />
                        <Stat label="Calls this month" value={`${sum((c) => c.calls_this_period)} · ${minutesFromSeconds(Math.round(sum((c) => c.seconds_this_period)))}`} />
                        <Stat label="Wallet balances" value={rupees(sum((c) => c.balance_paise))} />
                        <Stat label="Charged this month" value={rupees(sum((c) => c.spent_paise_this_period))} />
                    </div>
                    <Tabs defaultValue="customers">
                        <TabsList className="mb-2">
                            <TabsTrigger value="customers">Customers</TabsTrigger>
                            <TabsTrigger value="users">Users</TabsTrigger>
                            <TabsTrigger value="plans">Plans</TabsTrigger>
                            <TabsTrigger value="invoices">Invoices</TabsTrigger>
                        </TabsList>
                        <TabsContent value="customers">
                            <Section title="Customers" description="Their brand, domain and use this month. Open one to manage everything about it.">
                                <CustomersTable customers={shown} saving={saving} onRemove={setRemoving} />
                            </Section>
                        </TabsContent>
                        <TabsContent value="users">
                            <Section title="Users" description="Everybody in a white-label customer's team. Use the menu to block somebody.">
                                <UsersTab key={only} only={only} ids={list.map((c) => c.organization_id)} version={version} />
                            </Section>
                        </TabsContent>
                        <TabsContent value="plans">
                            <Section
                                title="Plans and wallets"
                                description="Give a plan, or add credit after a customer paid you. Their own price per minute is set on the customer's page."
                                link={<Link href="/admin/plans" className="shrink-0 text-sm text-primary underline-offset-4 hover:underline">All plans</Link>}
                            >
                                <PlansTable customers={shown} plans={plans} onAction={setAction} />
                            </Section>
                        </TabsContent>
                        <TabsContent value="invoices">
                            <Section title="Invoices" description="GST invoices of white-label customers, newest first.">
                                <InvoicesTab key={only} only={only} version={version} />
                            </Section>
                        </TabsContent>
                    </Tabs>
                </div>
            )}

            <GiveWhiteLabelDialog
                open={giving}
                customers={everyone}
                busy={saving}
                onGive={(c) => void setWhiteLabel(c.organization_id, nameOf(c), true)}
                onNew={() => { setGiving(false); setAdding(true); }}
                onClose={() => setGiving(false)}
            />
            <AddCustomerDialog
                open={adding}
                onClose={() => setAdding(false)}
                onDone={(made) => setWhiteLabel(made.organization_id, made.name, true)}
            />
            <CustomerActionDialog action={action} plans={plans} onClose={() => setAction(null)} onDone={load} />
            <Dialog open={removing !== null} onOpenChange={(o) => !o && setRemoving(null)}>
                <DialogContent>
                    <DialogHeader>
                        <DialogTitle>Remove white label from {removing && nameOf(removing)}?</DialogTitle>
                        <DialogDescription>
                            They see our name and logo again, and their domain stops showing their brand. Their agents, users and wallet
                            stay as they are, and their brand comes back if you give it again.
                        </DialogDescription>
                    </DialogHeader>
                    <DialogFooter>
                        <Button variant="ghost" onClick={() => setRemoving(null)}>Cancel</Button>
                        <Button
                            variant="destructive"
                            disabled={saving !== null}
                            onClick={() => removing && void setWhiteLabel(removing.organization_id, nameOf(removing), false)}
                        >
                            Remove
                        </Button>
                    </DialogFooter>
                </DialogContent>
            </Dialog>
        </>
    );
}

function Section({ title, description, link, children }: { title: string; description: string; link?: ReactNode; children: ReactNode }) {
    return (
        <Card>
            <CardHeader className="flex flex-row items-start justify-between gap-4 space-y-0">
                <div>
                    <CardTitle>{title}</CardTitle>
                    <CardDescription>{description}</CardDescription>
                </div>
                {link}
            </CardHeader>
            <CardContent>{children}</CardContent>
        </Card>
    );
}

function Stat({ label, value }: { label: string; value: string }) {
    return (
        <Card>
            <CardHeader className="pb-2">
                <CardDescription>{label}</CardDescription>
                <CardTitle className="text-xl">{value}</CardTitle>
            </CardHeader>
        </Card>
    );
}

function Nobody({ columns }: { columns: number }) {
    return (
        <TableRow>
            <TableCell colSpan={columns} className="py-8 text-center text-sm text-muted-foreground">
                No customer has white label yet. Press Give white label to start.
            </TableCell>
        </TableRow>
    );
}

function CustomerLink({ customer }: { customer: WhiteLabelCustomerOut }) {
    return <Link className="font-medium hover:underline" href={`/admin/customers/${customer.organization_id}`}>{nameOf(customer)}</Link>;
}

function CustomersTable({ customers, saving, onRemove }: {
    customers: WhiteLabelCustomerOut[];
    saving: number | null;
    onRemove: (customer: WhiteLabelCustomerOut) => void;
}) {
    return (
        <Table>
            <TableHeader>
                <TableRow>
                    <TableHead>Customer</TableHead>
                    <TableHead>Brand</TableHead>
                    <TableHead>Domain</TableHead>
                    <TableHead>Owner</TableHead>
                    <TableHead className="text-right">This month</TableHead>
                    <TableHead />
                </TableRow>
            </TableHeader>
            <TableBody>
                {customers.map((c) => (
                    <TableRow key={c.organization_id}>
                        <TableCell>
                            <CustomerLink customer={c} />
                            {c.suspended && <Badge variant="destructive" className="ml-2">Suspended</Badge>}
                            <div className="text-xs text-muted-foreground">#{c.organization_id} · {c.members} member{c.members === 1 ? '' : 's'}</div>
                            {!!c.signups && <div className="text-xs text-muted-foreground">{c.signups} sign-up{c.signups === 1 ? '' : 's'} on their page</div>}
                        </TableCell>
                        <TableCell>
                            {c.brand_name || c.logo_url ? (
                                <div className="flex items-center gap-2">
                                    {c.logo_url && (
                                        // eslint-disable-next-line @next/next/no-img-element
                                        <img src={c.logo_url} alt="" className="h-7 max-w-24 rounded object-contain ring-1 ring-border" />
                                    )}
                                    {c.primary_color && <span aria-hidden className="h-3 w-3 shrink-0 rounded-full ring-1 ring-border" style={{ backgroundColor: c.primary_color }} />}
                                    <span className="text-sm">{c.brand_name || 'No brand name'}</span>
                                </div>
                            ) : <span className="text-sm text-muted-foreground">Not set yet</span>}
                        </TableCell>
                        <TableCell>
                            {c.custom_domain ? (
                                <>
                                    <div className="font-mono text-xs">{c.custom_domain}</div>
                                    <DomainStatus organizationId={c.organization_id} domain={c.custom_domain} />
                                </>
                            ) : <span className="text-sm text-muted-foreground">Not set yet</span>}
                        </TableCell>
                        <TableCell className="text-sm">
                            {c.owner_email ?? <span className="text-muted-foreground">{c.invited_owner_email ? `Invited: ${c.invited_owner_email}` : 'No owner'}</span>}
                        </TableCell>
                        <TableCell className="text-right text-sm">
                            {c.calls_this_period} calls · {minutesFromSeconds(Math.round(c.seconds_this_period ?? 0))}
                            <div className="text-xs text-muted-foreground">
                                <Link className="hover:underline" href={`/admin/calls?customer=${c.organization_id}`}>See calls</Link>
                            </div>
                        </TableCell>
                        <TableCell className="text-right">
                            <div className="flex justify-end gap-1">
                                <Button size="sm" variant="outline" asChild>
                                    <Link href={`/admin/customers/${c.organization_id}`} aria-label={`Manage ${nameOf(c)}`}>Manage</Link>
                                </Button>
                                <Button size="sm" variant="ghost" disabled={saving === c.organization_id} aria-label={`Remove white label from ${nameOf(c)}`} onClick={() => onRemove(c)}>Remove</Button>
                            </div>
                        </TableCell>
                    </TableRow>
                ))}
                {customers.length === 0 && <Nobody columns={6} />}
            </TableBody>
        </Table>
    );
}

function PlansTable({ customers, plans, onAction }: {
    customers: WhiteLabelCustomerOut[];
    plans: PlanOut[];
    onAction: (action: CustomerAction) => void;
}) {
    return (
        <Table>
            <TableHeader>
                <TableRow>
                    <TableHead>Customer</TableHead>
                    <TableHead>Plan</TableHead>
                    <TableHead>Price</TableHead>
                    <TableHead className="text-right">Balance</TableHead>
                    <TableHead className="text-right">Charged this month</TableHead>
                    <TableHead />
                </TableRow>
            </TableHeader>
            <TableBody>
                {customers.map((c) => {
                    const price = c.own_price_paise ?? plans.find((p) => p.id === c.plan_id)?.price_per_minute_paise;
                    return (
                        <TableRow key={c.organization_id}>
                            <TableCell><CustomerLink customer={c} /></TableCell>
                            <TableCell className="text-sm">{c.billing_enabled ? (c.plan_name ?? '-') : <Badge variant="secondary">Billing off</Badge>}</TableCell>
                            <TableCell className="text-sm">
                                {c.billing_enabled ? (price == null ? '-' : perMinute(price)) : 'Free'}
                                {c.billing_enabled && c.own_price_paise != null && <span className="text-xs text-muted-foreground"> (own price)</span>}
                            </TableCell>
                            <TableCell className="text-right text-sm">
                                {c.billing_enabled ? rupees(c.balance_paise) : '-'}
                                {c.paused && <Badge variant="destructive" className="ml-2">Paused</Badge>}
                                {!c.paused && c.low_balance && <Badge variant="outline" className="ml-2">Low</Badge>}
                            </TableCell>
                            <TableCell className="text-right text-sm">{c.billing_enabled ? rupees(c.spent_paise_this_period) : 'not charged'}</TableCell>
                            <TableCell className="text-right">
                                {c.billing_enabled ? (
                                    <div className="flex justify-end gap-1">
                                        <Button size="sm" variant="outline" onClick={() => onAction({ kind: 'adjust', customer: c })}>Credit</Button>
                                        <Button size="sm" variant="ghost" onClick={() => onAction({ kind: 'plan', customer: c })}>Change plan</Button>
                                    </div>
                                ) : (
                                    <Button size="sm" onClick={() => onAction({ kind: 'enable', customer: c })}>Turn on billing</Button>
                                )}
                            </TableCell>
                        </TableRow>
                    );
                })}
                {customers.length === 0 && <Nobody columns={6} />}
            </TableBody>
        </Table>
    );
}

/** One page of something, loaded again when `version` changes. Late answers are dropped. */
function usePage<T>(fetchPage: (offset: number) => Promise<{ data?: T; error?: unknown }>, version: number, problem: string) {
    const [offset, setOffset] = useState(0);
    const [page, setPage] = useState<T | null>(null);
    const [error, setError] = useState<string | null>(null);
    const latest = useRef(0);

    const load = useCallback(async () => {
        const mine = ++latest.current;
        const res = await fetchPage(offset);
        if (mine !== latest.current) return;
        setError(res.error ? detailFromError(res.error, problem) : null);
        if (res.data) setPage(res.data);
    }, [fetchPage, offset, problem]);

    useEffect(() => {
        void load();
    }, [load, version]);

    return { page, error, offset, setOffset, load };
}

function UsersTab({ only, ids, version }: { only: string; ids: number[]; version: number }) {
    const fetchPage = useCallback(
        (offset: number) => adminUsersApiV1YvosAdminUsersGet({
            query: { limit: PAGE, offset, white_label: true, ...(only ? { organization_id: Number(only) } : {}) },
        }),
        [only],
    );
    const { page, error, offset, setOffset, load } = usePage<PlatformUserPage>(fetchPage, version, 'Could not load users.');
    return (
        <>
            {error && <p role="alert" className="mb-4 text-sm text-destructive">{error}</p>}
            {page && (
                <>
                    <AdminUsersTable users={page.users} shows={(id) => (only ? String(id) === only : ids.includes(id))} empty={!error} onDone={load} />
                    <Pager offset={offset} pageSize={PAGE} total={page.total} onChange={setOffset} />
                </>
            )}
        </>
    );
}

function InvoicesTab({ only, version }: { only: string; version: number }) {
    const fetchPage = useCallback(
        (offset: number) => adminInvoicesApiV1YvosAdminInvoicesGet({
            query: { limit: PAGE, offset, white_label: true, ...(only ? { organization_id: Number(only) } : {}) },
        }),
        [only],
    );
    const { page, error, offset, setOffset } = usePage<PlatformInvoicePage>(fetchPage, version, 'Could not load invoices.');

    const open = async (id: number) => {
        const res = await adminInvoiceHtmlApiV1YvosAdminInvoicesInvoiceIdGet({ path: { invoice_id: id }, parseAs: 'text' });
        if (res.error || typeof res.data !== 'string') toast.error('Could not open the invoice.');
        else openHtmlInNewTab(res.data);
    };

    return (
        <>
            {error && <p role="alert" className="mb-4 text-sm text-destructive">{error}</p>}
            {page && !page.online_payments && (
                <p className="mb-4 rounded-md border bg-muted/40 px-3 py-2 text-sm text-muted-foreground">
                    An invoice is made by itself when a customer pays online. Online payment is not connected yet, so credit you add by hand
                    makes no invoice.
                </p>
            )}
            {page && (
                <>
                    <Table>
                        <TableHeader>
                            <TableRow>
                                <TableHead>Invoice</TableHead>
                                <TableHead>Customer</TableHead>
                                <TableHead>Date</TableHead>
                                <TableHead className="text-right">GST</TableHead>
                                <TableHead className="text-right">Total</TableHead>
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {page.invoices.map((inv) => (
                                <TableRow key={inv.id}>
                                    <TableCell><button type="button" className="text-sm font-medium hover:underline" onClick={() => void open(inv.id)}>{inv.number}</button></TableCell>
                                    <TableCell className="text-sm">
                                        <Link className="hover:underline" href={`/admin/customers/${inv.organization_id}`}>{inv.organization_name || `Workspace ${inv.organization_id}`}</Link>
                                    </TableCell>
                                    <TableCell className="text-sm">{inv.issued_at ? new Date(inv.issued_at).toLocaleDateString() : '-'}</TableCell>
                                    <TableCell className="text-right text-sm">{rupees(inv.cgst_paise + inv.sgst_paise + inv.igst_paise)}</TableCell>
                                    <TableCell className="text-right text-sm">{rupees(inv.total_paise)}</TableCell>
                                </TableRow>
                            ))}
                            {page.invoices.length === 0 && (
                                <TableRow><TableCell colSpan={5} className="py-8 text-center text-sm text-muted-foreground">No invoices yet.</TableCell></TableRow>
                            )}
                        </TableBody>
                    </Table>
                    <Pager offset={offset} pageSize={PAGE} total={page.total} onChange={setOffset} />
                </>
            )}
        </>
    );
}

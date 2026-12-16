'use client';

/**
 * YourVoiceOS (fork add-on): the prepaid INR wallet shown on /billing when
 * billing is switched on for this workspace. Balance, plan, this month's use,
 * Razorpay top-up, GST billing details, ledger and invoices.
 */

import { AlertTriangle, FileText, RefreshCw, Wallet } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { toast } from 'sonner';

import {
    confirmTopupApiV1YvosBillingTopupConfirmPost,
    getBillingAccountApiV1YvosBillingAccountGet,
    getInvoiceHtmlApiV1YvosBillingInvoicesInvoiceIdGet,
    getLedgerApiV1YvosBillingLedgerGet,
    listInvoicesApiV1YvosBillingInvoicesGet,
    startTopupApiV1YvosBillingTopupPost,
    updateBillingProfileApiV1YvosBillingProfilePut,
} from '@/client/sdk.gen';
import type { BillingAccountOut, InvoiceOut, LedgerEntryOut, TopupOrderOut } from '@/client/types.gen';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Textarea } from '@/components/ui/textarea';
import { useAccess } from '@/context/AccessContext';
import { Perm } from '@/lib/access/permissions';
import { detailFromError } from '@/lib/apiError';

import { KIND_LABELS, minutesFromSeconds, openHtmlInNewTab, perMinute, rupees } from './format';

const LEDGER_PAGE = 25;
const QUICK_AMOUNTS = [500, 1000, 2500, 5000];

type RazorpayHandlerResponse = {
    razorpay_order_id: string;
    razorpay_payment_id: string;
    razorpay_signature: string;
};

type RazorpayInstance = { open: () => void; on: (event: string, cb: (r: unknown) => void) => void };
type RazorpayCtor = new (options: Record<string, unknown>) => RazorpayInstance;

function loadRazorpay(): Promise<RazorpayCtor> {
    const w = window as unknown as { Razorpay?: RazorpayCtor };
    if (w.Razorpay) return Promise.resolve(w.Razorpay);
    return new Promise((resolve, reject) => {
        const script = document.createElement('script');
        script.src = 'https://checkout.razorpay.com/v1/checkout.js';
        script.async = true;
        script.onload = () => (w.Razorpay ? resolve(w.Razorpay) : reject(new Error('Razorpay did not load')));
        script.onerror = () => reject(new Error('Could not load Razorpay checkout'));
        document.body.appendChild(script);
    });
}

export function WalletPanel({ initialAccount }: { initialAccount: BillingAccountOut }) {
    const { can } = useAccess();
    const canManage = can(Perm.ORG_MANAGE);
    const [account, setAccount] = useState<BillingAccountOut>(initialAccount);
    const [ledger, setLedger] = useState<LedgerEntryOut[]>([]);
    const [ledgerTotal, setLedgerTotal] = useState(0);
    const [ledgerOffset, setLedgerOffset] = useState(0);
    const [invoices, setInvoices] = useState<InvoiceOut[]>([]);
    const [amount, setAmount] = useState('1000');
    const [paying, setPaying] = useState(false);
    const [refreshing, setRefreshing] = useState(false);

    const loadAll = useCallback(async (offset: number) => {
        const [acc, led, inv] = await Promise.all([
            getBillingAccountApiV1YvosBillingAccountGet(),
            getLedgerApiV1YvosBillingLedgerGet({ query: { limit: LEDGER_PAGE, offset } }),
            listInvoicesApiV1YvosBillingInvoicesGet(),
        ]);
        if (acc.data) setAccount(acc.data);
        if (led.data) {
            setLedger(led.data.entries);
            setLedgerTotal(led.data.total);
        }
        if (inv.data) setInvoices(inv.data);
    }, []);

    useEffect(() => {
        void loadAll(ledgerOffset);
    }, [loadAll, ledgerOffset]);

    const refresh = async () => {
        setRefreshing(true);
        try {
            await loadAll(ledgerOffset);
        } finally {
            setRefreshing(false);
        }
    };

    const minRupees = (account.min_topup_paise ?? 0) / 100;
    const gstPercent = (account.gst_rate_bps ?? 0) / 100;
    const amountPaise = Math.round(Number(amount || 0) * 100);
    const gstPaise = Math.round((amountPaise * (account.gst_rate_bps ?? 0)) / 10_000);

    const startTopup = async () => {
        if (!Number.isFinite(amountPaise) || amountPaise <= 0) {
            toast.error('Enter an amount in rupees.');
            return;
        }
        setPaying(true);
        try {
            const res = await startTopupApiV1YvosBillingTopupPost({ body: { amount_paise: amountPaise } });
            if (res.error || !res.data) {
                toast.error(detailFromError(res.error, 'Could not start the payment.'));
                return;
            }
            const order: TopupOrderOut = res.data;
            const Razorpay = await loadRazorpay();
            const checkout = new Razorpay({
                key: order.key_id,
                order_id: order.razorpay_order_id,
                amount: order.total_paise,
                currency: order.currency,
                name: order.name,
                description: `Wallet top-up ${rupees(order.amount_paise)} + GST ${rupees(order.gst_paise)}`,
                prefill: { email: order.prefill_email ?? undefined, name: order.prefill_name ?? undefined },
                handler: async (response: RazorpayHandlerResponse) => {
                    const done = await confirmTopupApiV1YvosBillingTopupConfirmPost({ body: response });
                    if (done.error || !done.data) {
                        toast.error(
                            detailFromError(done.error, 'Payment received; the balance will update within a minute.'),
                        );
                    } else {
                        toast.success(`Added ${rupees(order.amount_paise)}. New balance ${rupees(done.data.balance_paise)}.`);
                    }
                    await loadAll(0);
                    setLedgerOffset(0);
                },
                modal: { ondismiss: () => setPaying(false) },
            });
            checkout.on('payment.failed', () => toast.error('The payment failed. No money was taken.'));
            checkout.open();
        } catch (err) {
            toast.error(err instanceof Error ? err.message : 'Could not open the payment window.');
        } finally {
            setPaying(false);
        }
    };

    const openInvoice = async (invoice: InvoiceOut) => {
        const res = await getInvoiceHtmlApiV1YvosBillingInvoicesInvoiceIdGet({
            path: { invoice_id: invoice.id },
            parseAs: 'text',
        });
        if (res.error || typeof res.data !== 'string') {
            toast.error('Could not open the invoice.');
            return;
        }
        openHtmlInNewTab(res.data);
    };

    const usage = account.usage_this_month;
    const low = (account.balance_paise ?? 0) <= (account.low_balance_paise ?? 0);

    return (
        <div className="space-y-6">
            {account.paused && (
                <div role="alert" className="flex items-start gap-3 rounded-lg border border-destructive/40 bg-destructive/10 p-4 text-sm">
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-destructive" />
                    <p>
                        <strong>Calls are paused.</strong> The wallet is empty, so new calls are blocked. Add money
                        and calls start again within a minute.
                    </p>
                </div>
            )}

            <div className="grid gap-4 md:grid-cols-3">
                <Card>
                    <CardHeader className="pb-2">
                        <CardDescription className="flex items-center gap-2"><Wallet className="h-4 w-4" />Wallet balance</CardDescription>
                        <CardTitle className="text-3xl">{rupees(account.balance_paise)}</CardTitle>
                    </CardHeader>
                    <CardContent className="text-xs text-muted-foreground">
                        {low && !account.paused ? (
                            <Badge variant="destructive">Low balance</Badge>
                        ) : (
                            <>Alert below {rupees(account.low_balance_paise)}</>
                        )}
                    </CardContent>
                </Card>
                <Card>
                    <CardHeader className="pb-2">
                        <CardDescription>Plan</CardDescription>
                        <CardTitle className="text-2xl">{account.plan ? perMinute(account.plan.price_per_minute_paise) : '-'}</CardTitle>
                    </CardHeader>
                    <CardContent className="text-xs text-muted-foreground">
                        {account.plan?.name ?? 'No plan'}
                        {account.plan ? ` · billed per ${account.plan.billing_increment_seconds} s` : ''}
                    </CardContent>
                </Card>
                <Card>
                    <CardHeader className="pb-2">
                        <CardDescription>This month</CardDescription>
                        <CardTitle className="text-2xl">{rupees(usage?.spent_paise)}</CardTitle>
                    </CardHeader>
                    <CardContent className="text-xs text-muted-foreground">
                        {usage?.calls ?? 0} calls · {minutesFromSeconds(usage?.seconds)}
                    </CardContent>
                </Card>
            </div>

            {canManage && (
                <Card>
                    <CardHeader>
                        <CardTitle>Add money</CardTitle>
                        <CardDescription>
                            {account.online_payments
                                ? `Pay by UPI, card or net banking. GST ${gstPercent}% is added and a GST invoice is made for every top-up.`
                                : 'Online payments are not set up yet. Ask your account manager to add credit.'}
                        </CardDescription>
                    </CardHeader>
                    {account.online_payments && (
                        <CardContent className="space-y-3">
                            <div className="flex flex-wrap gap-2">
                                {QUICK_AMOUNTS.filter((a) => a >= minRupees).map((a) => (
                                    <Button key={a} variant={amount === String(a) ? 'default' : 'outline'} size="sm" onClick={() => setAmount(String(a))}>
                                        {rupees(a * 100)}
                                    </Button>
                                ))}
                            </div>
                            <div className="flex flex-wrap items-end gap-3">
                                <div className="space-y-1">
                                    <Label htmlFor="yvos-topup">Amount (₹)</Label>
                                    <Input
                                        id="yvos-topup"
                                        inputMode="decimal"
                                        value={amount}
                                        onChange={(e) => setAmount(e.target.value.replace(/[^0-9.]/g, ''))}
                                        className="w-40"
                                    />
                                </div>
                                <p className="pb-2 text-sm text-muted-foreground">
                                    + GST {rupees(gstPaise)} = <strong className="text-foreground">{rupees(amountPaise + gstPaise)}</strong>
                                </p>
                                <Button onClick={() => void startTopup()} disabled={paying || amountPaise < (account.min_topup_paise ?? 0)}>
                                    {paying ? 'Opening…' : 'Pay now'}
                                </Button>
                            </div>
                            {minRupees > 0 && <p className="text-xs text-muted-foreground">Minimum top-up {rupees(account.min_topup_paise)}.</p>}
                        </CardContent>
                    )}
                </Card>
            )}

            <BillingProfileCard account={account} canManage={canManage} onSaved={setAccount} />

            <Card>
                <CardHeader className="flex flex-row items-center justify-between space-y-0">
                    <div>
                        <CardTitle>Transactions</CardTitle>
                        <CardDescription>Every top-up and every charged call.</CardDescription>
                    </div>
                    <Button variant="outline" size="sm" onClick={() => void refresh()} disabled={refreshing}>
                        <RefreshCw className={`h-4 w-4 ${refreshing ? 'animate-spin' : ''}`} />
                    </Button>
                </CardHeader>
                <CardContent>
                    {ledger.length === 0 ? (
                        <p className="text-sm text-muted-foreground">No transactions yet.</p>
                    ) : (
                        <Table>
                            <TableHeader>
                                <TableRow>
                                    <TableHead>Date</TableHead>
                                    <TableHead>Type</TableHead>
                                    <TableHead>Details</TableHead>
                                    <TableHead className="text-right">Amount</TableHead>
                                    <TableHead className="text-right">Balance</TableHead>
                                </TableRow>
                            </TableHeader>
                            <TableBody>
                                {ledger.map((row) => (
                                    <TableRow key={row.id}>
                                        <TableCell className="whitespace-nowrap text-sm">
                                            {row.created_at ? new Date(row.created_at).toLocaleString() : '-'}
                                        </TableCell>
                                        <TableCell>{KIND_LABELS[row.kind] ?? row.kind}</TableCell>
                                        <TableCell className="text-sm text-muted-foreground">
                                            {row.description ?? (row.workflow_run_id ? `Call #${row.workflow_run_id}` : '-')}
                                            {row.billed_seconds ? ` · ${minutesFromSeconds(row.billed_seconds)}` : ''}
                                        </TableCell>
                                        <TableCell className={`text-right font-medium ${row.amount_paise < 0 ? '' : 'text-emerald-600'}`}>
                                            {row.amount_paise > 0 ? '+' : ''}{rupees(row.amount_paise)}
                                        </TableCell>
                                        <TableCell className="text-right">{rupees(row.balance_after_paise)}</TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    )}
                    {ledgerTotal > LEDGER_PAGE && (
                        <div className="mt-3 flex items-center justify-end gap-2 text-sm">
                            <Button variant="outline" size="sm" disabled={ledgerOffset === 0} onClick={() => setLedgerOffset(Math.max(0, ledgerOffset - LEDGER_PAGE))}>
                                Newer
                            </Button>
                            <span className="text-muted-foreground">
                                {ledgerOffset + 1}–{Math.min(ledgerOffset + LEDGER_PAGE, ledgerTotal)} of {ledgerTotal}
                            </span>
                            <Button variant="outline" size="sm" disabled={ledgerOffset + LEDGER_PAGE >= ledgerTotal} onClick={() => setLedgerOffset(ledgerOffset + LEDGER_PAGE)}>
                                Older
                            </Button>
                        </div>
                    )}
                </CardContent>
            </Card>

            <Card>
                <CardHeader>
                    <CardTitle>GST invoices</CardTitle>
                    <CardDescription>One invoice for every top-up.</CardDescription>
                </CardHeader>
                <CardContent>
                    {invoices.length === 0 ? (
                        <p className="text-sm text-muted-foreground">No invoices yet.</p>
                    ) : (
                        <Table>
                            <TableHeader>
                                <TableRow>
                                    <TableHead>Invoice</TableHead>
                                    <TableHead>Date</TableHead>
                                    <TableHead className="text-right">Taxable</TableHead>
                                    <TableHead className="text-right">GST</TableHead>
                                    <TableHead className="text-right">Total</TableHead>
                                    <TableHead />
                                </TableRow>
                            </TableHeader>
                            <TableBody>
                                {invoices.map((inv) => (
                                    <TableRow key={inv.id}>
                                        <TableCell className="font-mono text-sm">{inv.number}</TableCell>
                                        <TableCell className="text-sm">{inv.issued_at ? new Date(inv.issued_at).toLocaleDateString() : '-'}</TableCell>
                                        <TableCell className="text-right">{rupees(inv.taxable_paise)}</TableCell>
                                        <TableCell className="text-right">{rupees(inv.cgst_paise + inv.sgst_paise + inv.igst_paise)}</TableCell>
                                        <TableCell className="text-right font-medium">{rupees(inv.total_paise)}</TableCell>
                                        <TableCell className="text-right">
                                            <Button variant="ghost" size="sm" onClick={() => void openInvoice(inv)}>
                                                <FileText className="mr-1 h-4 w-4" />View
                                            </Button>
                                        </TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    )}
                </CardContent>
            </Card>
        </div>
    );
}

function BillingProfileCard({
    account,
    canManage,
    onSaved,
}: {
    account: BillingAccountOut;
    canManage: boolean;
    onSaved: (a: BillingAccountOut) => void;
}) {
    const [name, setName] = useState(account.billing_name ?? '');
    const [email, setEmail] = useState(account.billing_email ?? '');
    const [gstin, setGstin] = useState(account.gstin ?? '');
    const [address, setAddress] = useState(account.billing_address ?? '');
    const [lowAlert, setLowAlert] = useState(String((account.low_balance_paise ?? 0) / 100));
    const [saving, setSaving] = useState(false);

    const save = async () => {
        setSaving(true);
        try {
            const res = await updateBillingProfileApiV1YvosBillingProfilePut({
                body: {
                    billing_name: name || null,
                    billing_email: email || null,
                    gstin: gstin || null,
                    billing_address: address || null,
                    low_balance_paise: Math.max(0, Math.round(Number(lowAlert || 0) * 100)),
                },
            });
            if (res.error || !res.data) {
                toast.error(detailFromError(res.error, 'Could not save billing details.'));
                return;
            }
            onSaved(res.data);
            toast.success('Billing details saved.');
        } finally {
            setSaving(false);
        }
    };

    return (
        <Card>
            <CardHeader>
                <CardTitle>Billing details</CardTitle>
                <CardDescription>Printed on your GST invoices. Add your GSTIN to claim input tax credit.</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4 md:grid-cols-2">
                <div className="space-y-1">
                    <Label htmlFor="yvos-bill-name">Business name</Label>
                    <Input id="yvos-bill-name" value={name} onChange={(e) => setName(e.target.value)} disabled={!canManage} />
                </div>
                <div className="space-y-1">
                    <Label htmlFor="yvos-bill-email">Billing email</Label>
                    <Input id="yvos-bill-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} disabled={!canManage} />
                </div>
                <div className="space-y-1">
                    <Label htmlFor="yvos-gstin">GSTIN (optional)</Label>
                    <Input
                        id="yvos-gstin"
                        value={gstin}
                        maxLength={15}
                        onChange={(e) => setGstin(e.target.value.toUpperCase())}
                        disabled={!canManage}
                        className="font-mono"
                    />
                </div>
                <div className="space-y-1">
                    <Label htmlFor="yvos-low">Low balance alert (₹)</Label>
                    <Input id="yvos-low" inputMode="decimal" value={lowAlert} onChange={(e) => setLowAlert(e.target.value.replace(/[^0-9.]/g, ''))} disabled={!canManage} />
                </div>
                <div className="space-y-1 md:col-span-2">
                    <Label htmlFor="yvos-address">Billing address</Label>
                    <Textarea id="yvos-address" rows={2} value={address} onChange={(e) => setAddress(e.target.value)} disabled={!canManage} />
                </div>
                {canManage && (
                    <div className="md:col-span-2">
                        <Button onClick={() => void save()} disabled={saving}>{saving ? 'Saving…' : 'Save details'}</Button>
                    </div>
                )}
            </CardContent>
        </Card>
    );
}

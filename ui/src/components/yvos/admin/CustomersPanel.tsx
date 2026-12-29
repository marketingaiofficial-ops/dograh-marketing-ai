"use client";

/**
 * YourVoiceOS (fork add-on): shared by the admin panel. Platform admin view of every customer
 * workspace: wallet, plan, this month's use. Turn billing on, change plan,
 * add or remove credit, manage per-minute plans.
 */

import { Download, Plus, RefreshCw } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { toast } from "sonner";

import {
    adminAdjustBalanceApiV1YvosAdminCustomersOrganizationIdAdjustPost,
    adminChangePlanApiV1YvosAdminCustomersOrganizationIdPlanPut,
    adminCreatePlanApiV1YvosAdminPlansPost,
    adminCustomersCsvApiV1YvosAdminCustomersCsvGet,
    adminEnableBillingApiV1YvosAdminCustomersOrganizationIdBillingPost,
    adminListCustomersApiV1YvosAdminCustomersGet,
    adminListPlansApiV1YvosAdminPlansGet,
    adminRunSweepApiV1YvosAdminBillingSweepPost,
    adminSetWhiteLabelApiV1YvosAdminCustomersOrganizationIdWhiteLabelPut,
    adminUpdatePlanApiV1YvosAdminPlansPlanIdPut,
} from "@/client/sdk.gen";
import type { CustomerOut, PlanOut } from "@/client/types.gen";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { minutesFromSeconds, perMinute, rupees, saveBlob } from "@/components/yvos/format";
import { detailFromError } from "@/lib/apiError";
import { useAuth } from "@/lib/auth";
import { getLocalTimezone } from "@/lib/dateTime";

import { AddCustomerDialog } from "./AddCustomerDialog";

export type CustomerAction = { kind: "enable" | "adjust" | "plan"; customer: CustomerOut } | null;

const toPaise = (value: string) => Math.round(Number(value || 0) * 100);

const FILTERS = {
    active: { label: "All customers", test: (c: CustomerOut) => !c.deleted },
    suspended: { label: "Suspended", test: (c: CustomerOut) => !c.deleted && !!c.suspended },
    paused: { label: "Paused: wallet empty", test: (c: CustomerOut) => !c.deleted && !!c.paused },
    low: { label: "Paused or low balance", test: (c: CustomerOut) => !c.deleted && (!!c.paused || !!c.low_balance) },
    billing: { label: "Billing on", test: (c: CustomerOut) => !c.deleted && !!c.billing_enabled },
    nobilling: { label: "Billing off", test: (c: CustomerOut) => !c.deleted && !c.billing_enabled },
    whitelabel: { label: "White-label on", test: (c: CustomerOut) => !c.deleted && !!c.white_label },
    deleted: { label: "Deleted", test: (c: CustomerOut) => !!c.deleted },
} as const;
type Filter = keyof typeof FILTERS;

export function CustomersPanel({ showPlans = true, detailHref, initialFilter }: {
    showPlans?: boolean;
    detailHref?: (id: number) => string;
    initialFilter?: string | null;
}) {
    const { user, loading: authLoading } = useAuth();
    const [customers, setCustomers] = useState<CustomerOut[]>([]);
    const [plans, setPlans] = useState<PlanOut[]>([]);
    const [error, setError] = useState<string | null>(null);
    const [loading, setLoading] = useState(true);
    const [search, setSearch] = useState("");
    const [filter, setFilter] = useState<Filter>(initialFilter && initialFilter in FILTERS ? (initialFilter as Filter) : "active");
    const [action, setAction] = useState<CustomerAction>(null);
    const [adding, setAdding] = useState(false);
    const [switching, setSwitching] = useState<number | null>(null);
    const [planEdit, setPlanEdit] = useState<PlanOut | "new" | null>(null);
    const hasFetched = useRef(false);

    const load = useCallback(async () => {
        setLoading(true);
        const [c, p] = await Promise.all([
            adminListCustomersApiV1YvosAdminCustomersGet({ query: { timezone: getLocalTimezone() } }),
            adminListPlansApiV1YvosAdminPlansGet(),
        ]);
        if (c.error) {
            setError(detailFromError(c.error, "Could not load customers. Platform admins only."));
        } else {
            setError(null);
            setCustomers(c.data ?? []);
        }
        if (!p.error) setPlans(p.data ?? []);
        setLoading(false);
    }, []);

    useEffect(() => {
        if (authLoading || !user || hasFetched.current) return;
        hasFetched.current = true;
        void load();
    }, [authLoading, user, load]);

    const shown = useMemo(() => {
        const q = search.trim().toLowerCase();
        const kept = customers.filter(FILTERS[filter].test);
        if (!q) return kept;
        return kept.filter((c) =>
            [c.name, c.owner_email, c.invited_owner_email, String(c.organization_id)].some((v) => v?.toLowerCase().includes(q)),
        );
    }, [customers, search, filter]);

    const totals = useMemo(() => ({
        workspaces: customers.filter((c) => !c.deleted).length,
        active: customers.filter((c) => c.billing_enabled && !c.deleted).length,
        balance: customers.filter((c) => !c.deleted).reduce((s, c) => s + (c.balance_paise ?? 0), 0),
        spent: customers.reduce((s, c) => s + (c.spent_paise_this_period ?? 0), 0),
        seconds: customers.reduce((s, c) => s + (c.billed_seconds_this_period ?? 0), 0),
    }), [customers]);

    const sweep = async () => {
        const res = await adminRunSweepApiV1YvosAdminBillingSweepPost();
        if (res.error) toast.error(detailFromError(res.error, "Sweep failed."));
        else toast.success("Finished calls charged.");
        await load();
    };

    const setWhiteLabel = async (c: CustomerOut, enabled: boolean) => {
        setSwitching(c.organization_id);
        const res = await adminSetWhiteLabelApiV1YvosAdminCustomersOrganizationIdWhiteLabelPut({
            path: { organization_id: c.organization_id },
            body: { enabled },
        });
        setSwitching(null);
        if (res.error) {
            toast.error(detailFromError(res.error, "Could not change white-label."));
            return;
        }
        setCustomers((all) => all.map((x) => (x.organization_id === c.organization_id ? { ...x, white_label: enabled } : x)));
        const who = c.name || `Workspace ${c.organization_id}`;
        toast.success(enabled ? `White-label is on for ${who}. Press Edit to set their brand.` : `White-label is off for ${who}. Their brand is hidden.`);
    };

    const download = async () => {
        const res = await adminCustomersCsvApiV1YvosAdminCustomersCsvGet({ query: { timezone: getLocalTimezone() }, parseAs: "blob" });
        if (res.error || !res.data) toast.error(detailFromError(res.error, "Could not download the list."));
        else saveBlob(res.data as unknown as Blob, "customers.csv");
    };

    return (
        <>
            <div className="mb-4 flex flex-wrap justify-end gap-2">
                {!showPlans && <Button onClick={() => setAdding(true)}><Plus className="mr-1 h-4 w-4" />Add customer</Button>}
                {!showPlans && <Button variant="outline" onClick={() => void download()}><Download className="mr-1 h-4 w-4" />Download CSV</Button>}
                <Button variant="outline" onClick={() => void sweep()}>Charge finished calls now</Button>
                <Button variant="outline" size="icon" aria-label="Refresh" onClick={() => void load()}>
                    <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
                </Button>
            </div>
            {error ? (
                <p className="text-sm text-destructive">{error}</p>
            ) : (
                <div className="space-y-6">
                    <div className="grid gap-4 md:grid-cols-4">
                        <Stat label="Workspaces" value={String(totals.workspaces)} />
                        <Stat label="Billing on" value={String(totals.active)} />
                        <Stat label="Wallet balances" value={rupees(totals.balance)} />
                        <Stat label="Charged this month" value={`${rupees(totals.spent)} · ${minutesFromSeconds(totals.seconds)}`} />
                    </div>

                    <Card>
                        <CardHeader className="flex flex-col justify-between gap-4 space-y-0 sm:flex-row sm:items-center">
                            <CardTitle>Customers</CardTitle>
                            <div className="flex flex-wrap gap-2">
                                <select
                                    aria-label="Show"
                                    value={filter}
                                    onChange={(e) => setFilter(e.target.value as Filter)}
                                    className="h-9 rounded-md border border-input bg-background px-3 text-sm"
                                >
                                    {(Object.keys(FILTERS) as Filter[]).map((f) => (
                                        <option key={f} value={f}>{FILTERS[f].label} ({customers.filter(FILTERS[f].test).length})</option>
                                    ))}
                                </select>
                                <Input placeholder="Search name, email or id" value={search} onChange={(e) => setSearch(e.target.value)} className="w-56" />
                            </div>
                        </CardHeader>
                        <CardContent>
                            <Table>
                                <TableHeader>
                                    <TableRow>
                                        <TableHead>Workspace</TableHead>
                                        <TableHead>Owner</TableHead>
                                        <TableHead>Plan</TableHead>
                                        <TableHead className="text-right">Balance</TableHead>
                                        <TableHead className="text-right">This month</TableHead>
                                        <TableHead>Last call</TableHead>
                                        <TableHead>White-label</TableHead>
                                        <TableHead />
                                    </TableRow>
                                </TableHeader>
                                <TableBody>
                                    {shown.map((c) => (
                                        <TableRow key={c.organization_id}>
                                            <TableCell>
                                                <div className="font-medium">
                                                    {detailHref ? (
                                                        <Link className="hover:underline" href={detailHref(c.organization_id)}>{c.name || `Workspace ${c.organization_id}`}</Link>
                                                    ) : (c.name || `Workspace ${c.organization_id}`)}
                                                    {c.suspended && <Badge variant="destructive" className="ml-2">Suspended</Badge>}
                                                </div>
                                                <div className="text-xs text-muted-foreground">
                                                    #{c.organization_id} · {c.members} member{c.members === 1 ? "" : "s"}
                                                    {c.deleted ? " · deleted" : ""}
                                                </div>
                                            </TableCell>
                                            <TableCell className="text-sm">{c.owner_email ?? (
                                                <span className="text-muted-foreground">{c.invited_owner_email ? `Invited: ${c.invited_owner_email}` : "No owner"}</span>
                                            )}</TableCell>
                                            <TableCell className="text-sm">
                                                {c.billing_enabled ? (c.plan_name ?? "-") : <Badge variant="secondary">Billing off</Badge>}
                                                {c.billing_enabled && c.own_price_paise != null && <div className="text-xs text-muted-foreground">own price {perMinute(c.own_price_paise)}</div>}
                                            </TableCell>
                                            <TableCell className="text-right">
                                                {c.billing_enabled ? rupees(c.balance_paise) : "-"}
                                                {c.paused && <Badge variant="destructive" className="ml-2">Paused</Badge>}
                                                {!c.paused && c.low_balance && <Badge variant="outline" className="ml-2">Low</Badge>}
                                            </TableCell>
                                            <TableCell className="text-right text-sm">
                                                {c.calls_this_period} calls · {minutesFromSeconds(Math.round(c.seconds_this_period ?? 0))}
                                                <div className="text-xs text-muted-foreground">{c.billing_enabled ? `${rupees(c.spent_paise_this_period)} charged` : "not charged"}</div>
                                            </TableCell>
                                            <TableCell className="text-sm">{c.last_call_at ? new Date(c.last_call_at).toLocaleDateString() : "-"}</TableCell>
                                            <TableCell>
                                                <div className="flex items-center gap-2">
                                                    <Switch
                                                        aria-label={`White-label for ${c.name || `Workspace ${c.organization_id}`}`}
                                                        checked={!!c.white_label}
                                                        disabled={c.deleted || switching === c.organization_id}
                                                        onCheckedChange={(on) => void setWhiteLabel(c, on)}
                                                    />
                                                    {detailHref && (
                                                        <Link
                                                            href={`${detailHref(c.organization_id)}?tab=whitelabel`}
                                                            aria-label={`Edit the brand of ${c.name || `Workspace ${c.organization_id}`}`}
                                                            className="text-xs text-primary underline-offset-4 hover:underline"
                                                        >
                                                            Edit
                                                        </Link>
                                                    )}
                                                </div>
                                            </TableCell>
                                            <TableCell className="text-right">
                                                {c.billing_enabled ? (
                                                    <div className="flex justify-end gap-1">
                                                        <Button size="sm" variant="outline" onClick={() => setAction({ kind: "adjust", customer: c })}>Credit</Button>
                                                        <Button size="sm" variant="ghost" onClick={() => setAction({ kind: "plan", customer: c })}>Plan</Button>
                                                    </div>
                                                ) : (
                                                    <Button size="sm" onClick={() => setAction({ kind: "enable", customer: c })} disabled={c.deleted}>Turn on billing</Button>
                                                )}
                                            </TableCell>
                                        </TableRow>
                                    ))}
                                    {shown.length === 0 && !loading && (
                                        <TableRow><TableCell colSpan={8} className="text-center text-sm text-muted-foreground">No workspaces.</TableCell></TableRow>
                                    )}
                                </TableBody>
                            </Table>
                        </CardContent>
                    </Card>

                    {showPlans && <Card>
                        <CardHeader className="flex flex-row items-center justify-between space-y-0">
                            <div>
                                <CardTitle>Plans</CardTitle>
                                <CardDescription>Per-minute prices in rupees. The default plan is used for new workspaces.</CardDescription>
                            </div>
                            <Button onClick={() => setPlanEdit("new")}>New plan</Button>
                        </CardHeader>
                        <CardContent>
                            <Table>
                                <TableHeader>
                                    <TableRow>
                                        <TableHead>Name</TableHead>
                                        <TableHead>Price</TableHead>
                                        <TableHead>Billed per</TableHead>
                                        <TableHead>Status</TableHead>
                                        <TableHead />
                                    </TableRow>
                                </TableHeader>
                                <TableBody>
                                    {plans.map((p) => (
                                        <TableRow key={p.id}>
                                            <TableCell className="font-medium">{p.name}{p.is_default && <Badge className="ml-2">Default</Badge>}</TableCell>
                                            <TableCell>{perMinute(p.price_per_minute_paise)}</TableCell>
                                            <TableCell>{p.billing_increment_seconds} s</TableCell>
                                            <TableCell>{p.is_active ? "Active" : <Badge variant="secondary">Hidden</Badge>}</TableCell>
                                            <TableCell className="text-right"><Button size="sm" variant="ghost" onClick={() => setPlanEdit(p)}>Edit</Button></TableCell>
                                        </TableRow>
                                    ))}
                                    {plans.length === 0 && (
                                        <TableRow><TableCell colSpan={5} className="text-center text-sm text-muted-foreground">No plans yet. Make one before turning billing on.</TableCell></TableRow>
                                    )}
                                </TableBody>
                            </Table>
                        </CardContent>
                    </Card>}
                </div>
            )}

            <CustomerActionDialog action={action} plans={plans} onClose={() => setAction(null)} onDone={load} />
            <AddCustomerDialog open={adding} onClose={() => setAdding(false)} onDone={load} />
            <PlanDialog plan={planEdit} onClose={() => setPlanEdit(null)} onDone={load} />
        </>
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

export function CustomerActionDialog({
    action,
    plans,
    onClose,
    onDone,
}: {
    action: CustomerAction;
    plans: PlanOut[];
    onClose: () => void;
    onDone: () => Promise<void>;
}) {
    const [planId, setPlanId] = useState<string>("");
    const [amount, setAmount] = useState("");
    const [note, setNote] = useState("");
    const [busy, setBusy] = useState(false);

    useEffect(() => {
        if (!action) return;
        const preferred = action.customer.plan_id ?? plans.find((p) => p.is_default)?.id ?? plans[0]?.id;
        setPlanId(preferred ? String(preferred) : "");
        setAmount("");
        setNote("");
    }, [action, plans]);

    if (!action) return null;
    const { kind, customer } = action;
    const orgId = customer.organization_id;

    const submit = async () => {
        setBusy(true);
        try {
            let res;
            if (kind === "enable") {
                res = await adminEnableBillingApiV1YvosAdminCustomersOrganizationIdBillingPost({
                    path: { organization_id: orgId },
                    body: { plan_id: planId ? Number(planId) : null, opening_credit_paise: amount ? toPaise(amount) : null },
                });
            } else if (kind === "plan") {
                res = await adminChangePlanApiV1YvosAdminCustomersOrganizationIdPlanPut({
                    path: { organization_id: orgId },
                    body: { plan_id: Number(planId) },
                });
            } else {
                res = await adminAdjustBalanceApiV1YvosAdminCustomersOrganizationIdAdjustPost({
                    path: { organization_id: orgId },
                    body: { amount_paise: toPaise(amount), note },
                });
            }
            if (res.error) {
                toast.error(detailFromError(res.error, "Could not save."));
                return;
            }
            toast.success("Saved.");
            onClose();
            await onDone();
        } finally {
            setBusy(false);
        }
    };

    const title = kind === "enable" ? "Turn on billing" : kind === "plan" ? "Change plan" : "Add or remove credit";
    const canSubmit = kind === "adjust"
        ? Number.isFinite(toPaise(amount)) && toPaise(amount) !== 0 && note.trim().length > 0
        : !!planId && (kind !== "enable" || Number.isFinite(toPaise(amount)));

    return (
        <Dialog open onOpenChange={(open) => !open && onClose()}>
            <DialogContent>
                <DialogHeader>
                    <DialogTitle>{title}</DialogTitle>
                    <DialogDescription>{customer.name || `Workspace ${orgId}`}</DialogDescription>
                </DialogHeader>
                <div className="space-y-4">
                    {kind !== "adjust" && (
                        <div className="space-y-1">
                            <Label>Plan</Label>
                            <Select value={planId} onValueChange={setPlanId}>
                                <SelectTrigger><SelectValue placeholder="Pick a plan" /></SelectTrigger>
                                <SelectContent>
                                    {plans.filter((p) => p.is_active).map((p) => (
                                        <SelectItem key={p.id} value={String(p.id)}>{p.name} · {perMinute(p.price_per_minute_paise)}</SelectItem>
                                    ))}
                                </SelectContent>
                            </Select>
                        </div>
                    )}
                    {kind === "enable" && (
                        <>
                            <div className="space-y-1">
                                <Label htmlFor="opening">Opening credit (₹, optional)</Label>
                                <Input id="opening" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value.replace(/[^0-9.]/g, ""))} />
                            </div>
                            <p className="text-xs text-muted-foreground">
                                Only calls from now on are charged. With a zero balance new calls are paused until money is added.
                            </p>
                        </>
                    )}
                    {kind === "adjust" && (
                        <>
                            <div className="space-y-1">
                                <Label htmlFor="adjust">Amount (₹). Use a minus sign to remove.</Label>
                                <Input id="adjust" value={amount} onChange={(e) => setAmount(e.target.value.replace(/[^0-9.-]/g, ""))} />
                            </div>
                            <div className="space-y-1">
                                <Label htmlFor="note">Reason (shown to the customer)</Label>
                                <Input id="note" value={note} maxLength={200} onChange={(e) => setNote(e.target.value)} />
                            </div>
                        </>
                    )}
                </div>
                <DialogFooter>
                    <Button variant="outline" onClick={onClose}>Cancel</Button>
                    <Button onClick={() => void submit()} disabled={busy || !canSubmit}>{busy ? "Saving…" : "Save"}</Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

export function PlanDialog({
    plan,
    onClose,
    onDone,
}: {
    plan: PlanOut | "new" | null;
    onClose: () => void;
    onDone: () => Promise<void>;
}) {
    const [name, setName] = useState("");
    const [description, setDescription] = useState("");
    const [price, setPrice] = useState("");
    const [increment, setIncrement] = useState("1");
    const [isDefault, setIsDefault] = useState(false);
    const [isActive, setIsActive] = useState(true);
    const [busy, setBusy] = useState(false);

    useEffect(() => {
        if (!plan) return;
        const p = plan === "new" ? null : plan;
        setName(p?.name ?? "");
        setDescription(p?.description ?? "");
        setPrice(p ? String(p.price_per_minute_paise / 100) : "6");
        setIncrement(String(p?.billing_increment_seconds ?? 1));
        setIsDefault(p?.is_default ?? false);
        setIsActive(p?.is_active ?? true);
    }, [plan]);

    if (!plan) return null;

    const submit = async () => {
        setBusy(true);
        try {
            const body = {
                name,
                description: description || null,
                price_per_minute_paise: toPaise(price),
                billing_increment_seconds: Number(increment) || 1,
                is_default: isDefault,
                is_active: isActive,
            };
            const res = plan === "new"
                ? await adminCreatePlanApiV1YvosAdminPlansPost({ body })
                : await adminUpdatePlanApiV1YvosAdminPlansPlanIdPut({ path: { plan_id: plan.id }, body });
            if (res.error) {
                toast.error(detailFromError(res.error, "Could not save the plan."));
                return;
            }
            toast.success("Plan saved.");
            onClose();
            await onDone();
        } finally {
            setBusy(false);
        }
    };

    return (
        <Dialog open onOpenChange={(open) => !open && onClose()}>
            <DialogContent>
                <DialogHeader>
                    <DialogTitle>{plan === "new" ? "New plan" : `Edit ${plan.name}`}</DialogTitle>
                    <DialogDescription>Price changes apply to calls charged from now on.</DialogDescription>
                </DialogHeader>
                <div className="grid gap-4 sm:grid-cols-2">
                    <div className="space-y-1 sm:col-span-2">
                        <Label htmlFor="plan-name">Name</Label>
                        <Input id="plan-name" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
                    </div>
                    <div className="space-y-1 sm:col-span-2">
                        <Label htmlFor="plan-desc">Description</Label>
                        <Input id="plan-desc" value={description} maxLength={500} onChange={(e) => setDescription(e.target.value)} />
                    </div>
                    <div className="space-y-1">
                        <Label htmlFor="plan-price">Price per minute (₹)</Label>
                        <Input id="plan-price" inputMode="decimal" value={price} onChange={(e) => setPrice(e.target.value.replace(/[^0-9.]/g, ""))} />
                    </div>
                    <div className="space-y-1">
                        <Label htmlFor="plan-inc">Billed per (seconds, 1-60)</Label>
                        <Input id="plan-inc" inputMode="numeric" value={increment} onChange={(e) => setIncrement(e.target.value.replace(/[^0-9]/g, ""))} />
                    </div>
                    <div className="flex items-center gap-2">
                        <Switch id="plan-default" checked={isDefault} onCheckedChange={setIsDefault} />
                        <Label htmlFor="plan-default">Default plan</Label>
                    </div>
                    <div className="flex items-center gap-2">
                        <Switch id="plan-active" checked={isActive} onCheckedChange={setIsActive} />
                        <Label htmlFor="plan-active">Active</Label>
                    </div>
                </div>
                <DialogFooter>
                    <Button variant="outline" onClick={onClose}>Cancel</Button>
                    <Button onClick={() => void submit()} disabled={busy || !name.trim() || !price || !Number.isFinite(toPaise(price))}>{busy ? "Saving…" : "Save"}</Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

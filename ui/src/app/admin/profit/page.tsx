'use client';

/**
 * YourVoiceOS (fork add-on): what customers paid for calls, what the
 * providers cost the platform, and the margin kept. Plus the provider rate
 * card the cost is worked out from.
 */

import { RefreshCw } from 'lucide-react';
import Link from 'next/link';
import { useCallback, useEffect, useState } from 'react';
import { toast } from 'sonner';

import {
    adminCreateRateApiV1YvosAdminRatesPost,
    adminDeleteRateApiV1YvosAdminRatesRateIdDelete,
    adminListRatesApiV1YvosAdminRatesGet,
    adminProfitApiV1YvosAdminProfitGet,
    adminUpdateRateApiV1YvosAdminRatesRateIdPut,
} from '@/client/sdk.gen';
import type { ProfitReportOut, ProviderRateOut } from '@/client/types.gen';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { AdminPage } from '@/components/yvos/admin/AdminShell';
import { minutesFromSeconds, rupees } from '@/components/yvos/format';
import { detailFromError } from '@/lib/apiError';
import { formatCalendarDate, getLocalTimezone } from '@/lib/dateTime';

const KINDS: Record<string, string> = {
    phone: 'Phone line',
    stt: 'Speech to text',
    tts: 'Voice',
    llm: 'AI model',
    live: 'Speech to speech',
};

function perMin(paise: number, seconds: number): string {
    if (!seconds) return '–';
    return `${rupees((paise * 60) / seconds)}/min`;
}

function pct(part: number, whole: number): string {
    if (!whole) return '–';
    return `${Math.round((part / whole) * 100)}%`;
}

/** Rate in paise shown as rupees with up to 4 decimals (₹0.0049). */
function rateRupees(paise: number | null | undefined): string {
    if (paise == null) return '–';
    return `₹${(paise / 100).toLocaleString('en-IN', { maximumFractionDigits: 4 })}`;
}

export default function AdminProfitPage() {
    const [days, setDays] = useState('30');
    const [report, setReport] = useState<ProfitReportOut | null>(null);
    const [rates, setRates] = useState<ProviderRateOut[]>([]);
    const [error, setError] = useState<string | null>(null);
    const [loading, setLoading] = useState(true);
    const [edit, setEdit] = useState<ProviderRateOut | 'new' | null>(null);

    const load = useCallback(async () => {
        setLoading(true);
        const [p, r] = await Promise.all([
            adminProfitApiV1YvosAdminProfitGet({ query: { days: Number(days), timezone: getLocalTimezone() } }),
            adminListRatesApiV1YvosAdminRatesGet(),
        ]);
        if (p.error) setError(detailFromError(p.error, 'Could not load the profit report.'));
        else {
            setError(null);
            setReport(p.data ?? null);
        }
        setRates(r.data ?? []);
        setLoading(false);
    }, [days]);

    useEffect(() => {
        void load();
    }, [load]);

    const t = report?.totals;
    const takeHome = report && t ? t.margin_paise - report.topups.est_gateway_fee_paise : 0;
    const serviceTotal = report ? Object.values(report.cost_by_service_paise).reduce((a, b) => a + b, 0) : 0;

    return (
        <AdminPage
            title="Profit"
            description="What customers paid for calls, what the providers cost you, and what you keep. Prices exclude GST."
            actions={
                <div className="flex items-center gap-2">
                    <Select value={days} onValueChange={setDays}>
                        <SelectTrigger className="w-36" aria-label="Period"><SelectValue /></SelectTrigger>
                        <SelectContent>
                            <SelectItem value="7">Last 7 days</SelectItem>
                            <SelectItem value="30">Last 30 days</SelectItem>
                            <SelectItem value="90">Last 90 days</SelectItem>
                            <SelectItem value="365">Last 12 months</SelectItem>
                        </SelectContent>
                    </Select>
                    <Button variant="outline" size="icon" aria-label="Refresh" onClick={() => void load()}>
                        <RefreshCw className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
                    </Button>
                </div>
            }
        >
            {error && <p className="text-sm text-destructive">{error}</p>}
            {report && t && (
                <div className="space-y-6">
                    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                        <Stat label="Charged for calls" value={rupees(t.revenue_paise)} note={`${t.calls} calls · ${minutesFromSeconds(t.seconds)}`} />
                        <Stat label="Provider cost" value={rupees(t.cost_paise)} note={`${perMin(t.cost_paise, t.seconds)} on average`} />
                        <Stat label="Margin" value={rupees(t.margin_paise)} note={`${pct(t.margin_paise, t.revenue_paise)} of what you charged · ${perMin(t.margin_paise, t.seconds)}`} highlight />
                        <Stat label="Average price" value={perMin(t.revenue_paise, t.seconds)} note="what customers paid per minute" />
                    </div>
                    <div className="grid gap-4 sm:grid-cols-3">
                        <Stat label="Top-ups paid" value={rupees(report.topups.collected_paise)} note={`${report.topups.count} payments · ${rupees(report.topups.wallet_paise)} credit + ${rupees(report.topups.gst_paise)} GST`} />
                        <Stat label="Payment gateway fee (est.)" value={rupees(report.topups.est_gateway_fee_paise)} note={`${(report.gateway_fee_bps / 100).toFixed(2)}% of payments (Razorpay 2% + GST)`} />
                        <Stat label="Take-home (est.)" value={rupees(takeHome)} note="margin minus gateway fee, before your server costs and income tax" />
                    </div>
                    {(t.calls_without_cost ?? 0) > 0 && (
                        <p className="text-xs text-muted-foreground">{t.calls_without_cost} older call(s) were charged before cost tracking started and count as zero cost.</p>
                    )}
                    {report.unpriced.length > 0 && (
                        <Card className="border-amber-500/60">
                            <CardHeader>
                                <CardTitle className="text-base">Some services have no rate yet</CardTitle>
                                <CardDescription>Their cost counts as zero until you add a rate below.</CardDescription>
                            </CardHeader>
                            <CardContent className="flex flex-wrap gap-2">
                                {report.unpriced.map((u) => (
                                    <Badge key={u.service} variant="outline">{u.service} · {u.calls} call{u.calls === 1 ? '' : 's'}</Badge>
                                ))}
                            </CardContent>
                        </Card>
                    )}

                    <div className="grid gap-6 lg:grid-cols-3">
                        <Card>
                            <CardHeader>
                                <CardTitle>Cost by service</CardTitle>
                                <CardDescription>Where the provider money goes</CardDescription>
                            </CardHeader>
                            <CardContent className="space-y-3">
                                {Object.keys(KINDS).map((k) => {
                                    const v = report.cost_by_service_paise[k] ?? 0;
                                    return (
                                        <div key={k} className="space-y-1">
                                            <div className="flex justify-between text-sm"><span>{KINDS[k]}</span><span>{rupees(v)}</span></div>
                                            <div className="h-2 rounded bg-muted">
                                                <div className="h-2 rounded bg-primary" style={{ width: serviceTotal ? `${(v / serviceTotal) * 100}%` : '0%' }} />
                                            </div>
                                        </div>
                                    );
                                })}
                            </CardContent>
                        </Card>
                        <Card className="min-w-0 lg:col-span-2">
                            <CardHeader>
                                <CardTitle>By customer</CardTitle>
                            </CardHeader>
                            <CardContent>
                                <Table>
                                    <TableHeader>
                                        <TableRow>
                                            <TableHead>Customer</TableHead>
                                            <TableHead className="text-right">Minutes</TableHead>
                                            <TableHead className="text-right">Charged</TableHead>
                                            <TableHead className="text-right">Cost</TableHead>
                                            <TableHead className="text-right">Margin</TableHead>
                                        </TableRow>
                                    </TableHeader>
                                    <TableBody>
                                        {report.customers.map((c) => (
                                            <TableRow key={c.organization_id}>
                                                <TableCell><Link className="font-medium hover:underline" href={`/admin/customers/${c.organization_id}`}>{c.name}</Link></TableCell>
                                                <TableCell className="text-right">{(c.seconds / 60).toFixed(1)}</TableCell>
                                                <TableCell className="text-right">{rupees(c.revenue_paise)}</TableCell>
                                                <TableCell className="text-right">{rupees(c.cost_paise)}</TableCell>
                                                <TableCell className={`text-right font-medium ${c.margin_paise < 0 ? 'text-destructive' : ''}`}>
                                                    {rupees(c.margin_paise)} <span className="text-xs text-muted-foreground">{pct(c.margin_paise, c.revenue_paise)}</span>
                                                </TableCell>
                                            </TableRow>
                                        ))}
                                        {report.customers.length === 0 && (
                                            <TableRow><TableCell colSpan={5} className="text-center text-sm text-muted-foreground">No billed calls in this period.</TableCell></TableRow>
                                        )}
                                    </TableBody>
                                </Table>
                            </CardContent>
                        </Card>
                    </div>

                    {report.daily.length > 0 && (
                        <Card>
                            <CardHeader><CardTitle>By day</CardTitle></CardHeader>
                            <CardContent>
                                <Table>
                                    <TableHeader>
                                        <TableRow>
                                            <TableHead>Day</TableHead>
                                            <TableHead className="text-right">Calls</TableHead>
                                            <TableHead className="text-right">Charged</TableHead>
                                            <TableHead className="text-right">Cost</TableHead>
                                            <TableHead className="text-right">Margin</TableHead>
                                        </TableRow>
                                    </TableHeader>
                                    <TableBody>
                                        {[...report.daily].reverse().map((d) => (
                                            <TableRow key={String(d.day)}>
                                                <TableCell>{formatCalendarDate(String(d.day))}</TableCell>
                                                <TableCell className="text-right">{d.calls}</TableCell>
                                                <TableCell className="text-right">{rupees(d.revenue_paise)}</TableCell>
                                                <TableCell className="text-right">{rupees(d.cost_paise)}</TableCell>
                                                <TableCell className="text-right font-medium">{rupees(d.margin_paise)}</TableCell>
                                            </TableRow>
                                        ))}
                                    </TableBody>
                                </Table>
                            </CardContent>
                        </Card>
                    )}
                </div>
            )}

            <Card className="mt-6">
                <CardHeader className="flex flex-col items-start justify-between gap-4 space-y-0 sm:flex-row">
                    <div>
                        <CardTitle>Provider rates</CardTitle>
                        <CardDescription>
                            What each provider charges you. Each finished call is priced from what it actually used (minutes, characters, tokens). A change applies to calls charged from now on.
                        </CardDescription>
                    </div>
                    <Button onClick={() => setEdit('new')}>Add rate</Button>
                </CardHeader>
                <CardContent>
                    <Table>
                        <TableHeader>
                            <TableRow>
                                <TableHead>Service</TableHead>
                                <TableHead>Provider / model</TableHead>
                                <TableHead>Matches</TableHead>
                                <TableHead className="text-right">Price</TableHead>
                                <TableHead />
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {rates.map((r) => (
                                <TableRow key={r.id} className={r.is_active ? '' : 'opacity-50'}>
                                    <TableCell>{KINDS[r.kind] ?? r.kind}</TableCell>
                                    <TableCell className="font-medium">{r.label}</TableCell>
                                    <TableCell><code className="text-xs">{r.match}</code></TableCell>
                                    <TableCell className="text-right">
                                        {rateRupees(r.price_in_paise)}
                                        {r.price_out_paise != null && <> in / {rateRupees(r.price_out_paise)} out</>}
                                        {r.price_audio_in_paise != null && (
                                            <div className="text-xs">audio {rateRupees(r.price_audio_in_paise)} in / {rateRupees(r.price_audio_out_paise ?? r.price_out_paise ?? r.price_in_paise)} out</div>
                                        )}
                                        <div className="text-xs text-muted-foreground">{r.unit}</div>
                                    </TableCell>
                                    <TableCell className="text-right"><Button size="sm" variant="ghost" onClick={() => setEdit(r)}>Edit</Button></TableCell>
                                </TableRow>
                            ))}
                        </TableBody>
                    </Table>
                </CardContent>
            </Card>
            <RateDialog rate={edit} onClose={() => setEdit(null)} onDone={load} />
        </AdminPage>
    );
}

function Stat({ label, value, note, highlight }: { label: string; value: string; note?: string; highlight?: boolean }) {
    return (
        <Card className={highlight ? 'border-primary/60' : undefined}>
            <CardHeader className="pb-2">
                <CardDescription>{label}</CardDescription>
                <CardTitle className="text-2xl">{value}</CardTitle>
            </CardHeader>
            {note && <CardContent className="pt-0 text-xs text-muted-foreground">{note}</CardContent>}
        </Card>
    );
}

const UNIT_HINT: Record<string, string> = {
    phone: '₹ per minute of call',
    stt: '₹ per minute of audio',
    tts: '₹ per 1,000 characters',
    llm: '₹ per 1M tokens',
    live: '₹ per minute of session',
};

function RateDialog({ rate, onClose, onDone }: { rate: ProviderRateOut | 'new' | null; onClose: () => void; onDone: () => Promise<void> }) {
    const [kind, setKind] = useState('tts');
    const [label, setLabel] = useState('');
    const [match, setMatch] = useState('');
    const [priceIn, setPriceIn] = useState('');
    const [priceOut, setPriceOut] = useState('');
    const [audioIn, setAudioIn] = useState('');
    const [audioOut, setAudioOut] = useState('');
    const [active, setActive] = useState(true);
    const [busy, setBusy] = useState(false);

    useEffect(() => {
        if (!rate) return;
        const r = rate === 'new' ? null : rate;
        setKind(r?.kind ?? 'tts');
        setLabel(r?.label ?? '');
        setMatch(r?.match ?? '');
        setPriceIn(r ? String(r.price_in_paise / 100) : '');
        setPriceOut(r?.price_out_paise != null ? String(r.price_out_paise / 100) : '');
        setAudioIn(r?.price_audio_in_paise != null ? String(r.price_audio_in_paise / 100) : '');
        setAudioOut(r?.price_audio_out_paise != null ? String(r.price_audio_out_paise / 100) : '');
        setActive(r?.is_active ?? true);
    }, [rate]);

    if (!rate) return null;

    const toPaise = (v: string) => Math.round(Number(v) * 100 * 10000) / 10000;

    const submit = async () => {
        setBusy(true);
        try {
            const body = {
                kind,
                label,
                match,
                price_in_paise: toPaise(priceIn || '0'),
                price_out_paise: kind === 'llm' && priceOut !== '' ? toPaise(priceOut) : null,
                price_audio_in_paise: kind === 'llm' && audioIn !== '' ? toPaise(audioIn) : null,
                price_audio_out_paise: kind === 'llm' && audioOut !== '' ? toPaise(audioOut) : null,
                is_active: active,
            };
            const res = rate === 'new'
                ? await adminCreateRateApiV1YvosAdminRatesPost({ body })
                : await adminUpdateRateApiV1YvosAdminRatesRateIdPut({ path: { rate_id: rate.id }, body });
            if (res.error) {
                toast.error(detailFromError(res.error, 'Could not save the rate.'));
                return;
            }
            toast.success('Rate saved.');
            onClose();
            await onDone();
        } finally {
            setBusy(false);
        }
    };

    const remove = async () => {
        if (rate === 'new') return;
        const res = await adminDeleteRateApiV1YvosAdminRatesRateIdDelete({ path: { rate_id: rate.id } });
        if (res.error) toast.error(detailFromError(res.error, 'Could not delete the rate.'));
        else {
            onClose();
            await onDone();
        }
    };

    return (
        <Dialog open onOpenChange={(open) => !open && onClose()}>
            <DialogContent>
                <DialogHeader>
                    <DialogTitle>{rate === 'new' ? 'Add provider rate' : `Edit ${rate.label}`}</DialogTitle>
                    <DialogDescription>
                        &quot;Matches&quot; is part of the model name recorded for each call, for example <code>saaras</code>, <code>bulbul:v3</code> or <code>gemini-2.5-flash</code>. Use <code>*</code> for the phone line.
                    </DialogDescription>
                </DialogHeader>
                <div className="grid gap-3">
                    <div className="grid gap-1">
                        <Label>Service</Label>
                        <Select value={kind} onValueChange={setKind}>
                            <SelectTrigger aria-label="Service"><SelectValue /></SelectTrigger>
                            <SelectContent>
                                {Object.entries(KINDS).map(([k, v]) => <SelectItem key={k} value={k}>{v}</SelectItem>)}
                            </SelectContent>
                        </Select>
                    </div>
                    <div className="grid gap-1">
                        <Label htmlFor="rate-label">Name</Label>
                        <Input id="rate-label" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Sarvam bulbul v3 voice" />
                    </div>
                    <div className="grid gap-1">
                        <Label htmlFor="rate-match">Matches</Label>
                        <Input id="rate-match" value={match} onChange={(e) => setMatch(e.target.value)} placeholder="bulbul:v3" />
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                        <div className="grid gap-1">
                            <Label htmlFor="rate-in">{kind === 'llm' ? 'Input price' : 'Price'}</Label>
                            <Input id="rate-in" type="number" min="0" step="0.0001" value={priceIn} onChange={(e) => setPriceIn(e.target.value)} />
                            <span className="text-xs text-muted-foreground">{UNIT_HINT[kind]}</span>
                        </div>
                        {kind === 'llm' && (
                            <div className="grid gap-1">
                                <Label htmlFor="rate-out">Output price</Label>
                                <Input id="rate-out" type="number" min="0" step="0.0001" value={priceOut} onChange={(e) => setPriceOut(e.target.value)} />
                                <span className="text-xs text-muted-foreground">{UNIT_HINT.llm}</span>
                            </div>
                        )}
                        {kind === 'llm' && (
                            <>
                                <div className="grid gap-1">
                                    <Label htmlFor="rate-audio-in">Audio input price</Label>
                                    <Input id="rate-audio-in" type="number" min="0" step="0.0001" value={audioIn} onChange={(e) => setAudioIn(e.target.value)} placeholder="Same as input" />
                                    <span className="text-xs text-muted-foreground">Speech-to-speech models only</span>
                                </div>
                                <div className="grid gap-1">
                                    <Label htmlFor="rate-audio-out">Audio output price</Label>
                                    <Input id="rate-audio-out" type="number" min="0" step="0.0001" value={audioOut} onChange={(e) => setAudioOut(e.target.value)} placeholder="Same as output" />
                                    <span className="text-xs text-muted-foreground">Speech-to-speech models only</span>
                                </div>
                            </>
                        )}
                    </div>
                    <label className="flex items-center gap-2 text-sm"><Switch checked={active} onCheckedChange={setActive} aria-label="Active" />Active</label>
                </div>
                <DialogFooter className="gap-2 sm:justify-between">
                    {rate !== 'new' ? <Button variant="ghost" className="text-destructive" onClick={() => void remove()}>Delete</Button> : <span />}
                    <Button disabled={busy || !label || !match} onClick={() => void submit()}>Save</Button>
                </DialogFooter>
            </DialogContent>
        </Dialog>
    );
}

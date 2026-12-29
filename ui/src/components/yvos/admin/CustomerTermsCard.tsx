'use client';

// YourVoiceOS (fork add-on): the price per minute and the number of calls at
// once agreed with one customer. An empty box means the usual.

import { useEffect, useState } from 'react';
import { toast } from 'sonner';

import { adminSetCustomerTermsApiV1YvosAdminCustomersOrganizationIdTermsPut } from '@/client/sdk.gen';
import type { PlanOut, WorkspaceDetailOut } from '@/client/types.gen';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { perMinute } from '@/components/yvos/format';
import { detailFromError } from '@/lib/apiError';

const MAX_CALLS = 1000;
const MAX_PRICE = 100_000;

const priceText = (paise: number | null | undefined) => (paise == null ? '' : String(paise / 100));
const limitText = (limit: number | null | undefined) => (limit == null ? '' : String(limit));

export function CustomerTermsCard({ detail, plan, onSaved }: {
    detail: WorkspaceDetailOut;
    /** The customer's plan with its usual price. */
    plan?: PlanOut;
    onSaved: (detail: WorkspaceDetailOut) => void;
}) {
    const savedPrice = priceText(detail.own_price_paise);
    const savedLimit = limitText(detail.call_limit);
    const [price, setPrice] = useState(savedPrice);
    const [limit, setLimit] = useState(savedLimit);
    const [busy, setBusy] = useState(false);
    const billing = detail.billing.enabled;

    useEffect(() => setPrice(savedPrice), [savedPrice]);
    useEffect(() => setLimit(savedLimit), [savedLimit]);

    const priceOk = /^(\d+(\.\d{1,2})?)?$/.test(price.trim()) && Number(price) <= MAX_PRICE;
    const limitOk = limit.trim() === '' || (/^\d+$/.test(limit.trim()) && Number(limit) >= 1 && Number(limit) <= MAX_CALLS);
    const changed = price.trim() !== savedPrice || limit.trim() !== savedLimit;

    const save = async () => {
        setBusy(true);
        const res = await adminSetCustomerTermsApiV1YvosAdminCustomersOrganizationIdTermsPut({
            path: { organization_id: detail.organization_id },
            body: {
                own_price_paise: price.trim() === '' ? null : Math.round(Number(price) * 100),
                call_limit: limit.trim() === '' ? null : Number(limit),
            },
        });
        setBusy(false);
        if (res.error || !res.data) {
            toast.error(detailFromError(res.error, 'Could not save.'));
            return;
        }
        toast.success('Saved for this customer only.');
        onSaved(res.data);
    };

    return (
        <Card>
            <CardHeader>
                <CardTitle>Own price and call limit</CardTitle>
                <CardDescription>Only for this customer. Leave a box empty for the usual.</CardDescription>
            </CardHeader>
            <CardContent>
                <form
                    className="grid items-start gap-4 sm:grid-cols-[1fr_1fr_auto]"
                    onSubmit={(e) => {
                        e.preventDefault();
                        void save();
                    }}
                >
                    <div className="space-y-2">
                        <Label htmlFor="own-price">Price per minute (₹)</Label>
                        <Input id="own-price" inputMode="decimal" value={price} disabled={!billing || detail.deleted} aria-invalid={!priceOk} onChange={(e) => setPrice(e.target.value)} placeholder={priceText(plan?.price_per_minute_paise)} />
                        <p className={`text-xs ${priceOk ? 'text-muted-foreground' : 'text-destructive'}`}>
                            {!priceOk ? 'Type an amount like 3.50.'
                                : !billing ? 'Turn on billing to set a price.'
                                    : plan ? `Usual price on ${plan.name}: ${perMinute(plan.price_per_minute_paise)}` : 'Used for calls charged from now on.'}
                        </p>
                    </div>
                    <div className="space-y-2">
                        <Label htmlFor="call-limit">Calls at the same time</Label>
                        <Input id="call-limit" inputMode="numeric" value={limit} disabled={detail.deleted} aria-invalid={!limitOk} onChange={(e) => setLimit(e.target.value)} placeholder={String(detail.default_call_limit)} />
                        <p className={`text-xs ${limitOk ? 'text-muted-foreground' : 'text-destructive'}`}>
                            {!limitOk ? `Type a whole number from 1 to ${MAX_CALLS}.`
                                : detail.suspended || detail.billing.paused ? 'Calls are blocked now. This limit is used once they start again.'
                                    : `Usual limit: ${detail.default_call_limit}`}
                        </p>
                    </div>
                    <Button type="submit" className="sm:mt-[22px]" disabled={busy || !changed || !priceOk || !limitOk || detail.deleted}>Save</Button>
                </form>
            </CardContent>
        </Card>
    );
}

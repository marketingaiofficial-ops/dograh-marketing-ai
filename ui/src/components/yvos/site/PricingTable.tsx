"use client";

import { Check } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

import { ADD_ONS, ENTERPRISE, PAY_AS_YOU_GO, planPrice, PLANS, rupees } from "./plans";

function planLink(name: string, email?: string) {
    return email ? `mailto:${email}?subject=${encodeURIComponent(`YourVoiceOS ${name} plan`)}` : "/auth/signup";
}

export function PricingTable({ email, gstPercent }: { email?: string; gstPercent: number }) {
    const [yearly, setYearly] = useState(false);
    return (
        <div className="space-y-10">
            <div className="flex justify-center">
                <div role="group" aria-label="Billing period" className="inline-flex rounded-lg border border-border p-1">
                    {[false, true].map((value) => (
                        <button
                            key={String(value)}
                            type="button"
                            aria-pressed={yearly === value}
                            onClick={() => setYearly(value)}
                            className={cn(
                                "rounded-md px-4 py-1.5 text-sm font-medium transition-colors",
                                yearly === value ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground",
                            )}
                        >
                            {value ? "Yearly, 2 months free" : "Monthly"}
                        </button>
                    ))}
                </div>
            </div>

            <div className="grid gap-5 lg:grid-cols-3">
                {PLANS.map((plan) => {
                    const price = planPrice(plan, yearly);
                    return (
                        <section
                            key={plan.name}
                            aria-label={`${plan.name} plan`}
                            className={cn(
                                "flex flex-col rounded-xl border bg-card p-6 text-card-foreground",
                                plan.popular ? "border-cta ring-1 ring-cta" : "border-border/70",
                            )}
                        >
                            <div className="flex min-h-6 items-center justify-between gap-2">
                                <h2 className="text-lg font-semibold">{plan.name}</h2>
                                {plan.popular ? (
                                    <span className="rounded-full bg-cta px-2.5 py-0.5 text-xs font-medium text-cta-foreground">Most popular</span>
                                ) : null}
                            </div>
                            <p className="mt-4 flex items-baseline gap-1.5">
                                <span className="text-4xl font-semibold tracking-tight tabular-nums">{rupees(price.perMonth)}</span>
                                <span className="text-sm text-muted-foreground">a month</span>
                            </p>
                            <p className="mt-1 text-sm text-muted-foreground">
                                {yearly ? `${rupees(price.yearlyTotal)} billed once a year` : "Billed every month"}
                            </p>
                            <p className="mt-5 text-sm">
                                <strong className="font-semibold">{plan.minutes.toLocaleString("en-IN")} minutes</strong> every month,{" "}
                                {rupees(price.perMinute, 2)} a minute. Extra minutes {rupees(plan.extraMinute, 2)}.
                            </p>
                            <ul className="mb-6 mt-5 space-y-2.5 text-sm">
                                {plan.features.map((feature) => (
                                    <li key={feature} className="flex gap-2.5">
                                        <Check aria-hidden className="mt-0.5 h-4 w-4 shrink-0 text-cta" />
                                        {feature}
                                    </li>
                                ))}
                            </ul>
                            <Button asChild className="mt-auto" variant={plan.popular ? "default" : "outline"}>
                                <a href={planLink(plan.name, email)}>Get {plan.name}</a>
                            </Button>
                        </section>
                    );
                })}
            </div>

            <div className="grid gap-5 md:grid-cols-2">
                <section className="rounded-xl border border-border/70 p-6">
                    <h2 className="text-lg font-semibold">Pay as you go</h2>
                    <p className="mt-2 text-sm leading-6 text-muted-foreground">
                        {rupees(PAY_AS_YOU_GO.perMinute, 2)} a minute with no monthly plan. Top up from{" "}
                        {rupees(PAY_AS_YOU_GO.minimumTopUp)} and pay only for connected time.
                    </p>
                    <Button asChild variant="outline" className="mt-4"><Link href="/auth/signup">Create account</Link></Button>
                </section>
                <section className="rounded-xl border border-border/70 p-6">
                    <h2 className="text-lg font-semibold">Enterprise</h2>
                    <p className="mt-2 text-sm leading-6 text-muted-foreground">
                        From {rupees(ENTERPRISE.perMinute, 2)} a minute at {ENTERPRISE.minutes.toLocaleString("en-IN")} minutes a
                        month or more, with limits set for your team.
                    </p>
                    {email ? (
                        <Button asChild variant="outline" className="mt-4"><a href={planLink("Enterprise", email)}>Contact us</a></Button>
                    ) : null}
                </section>
            </div>

            <section>
                <h2 className="text-lg font-semibold">Add-ons</h2>
                <dl className="mt-3 divide-y divide-border/60 border-y border-border/60 text-sm">
                    {ADD_ONS.map((item) => (
                        <div key={item.name} className="flex justify-between gap-4 py-3">
                            <dt>{item.name}</dt>
                            <dd className="text-right tabular-nums text-muted-foreground">{item.price}</dd>
                        </div>
                    ))}
                </dl>
            </section>

            <p className="text-sm text-muted-foreground">
                Prices do not include {gstPercent}% GST. Calls are billed per second of connected time. Included minutes
                reset every month and do not carry over.
            </p>
        </div>
    );
}

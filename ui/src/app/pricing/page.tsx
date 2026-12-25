import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { PricingTable } from "@/components/yvos/site/PricingTable";
import { PublicPage } from "@/components/yvos/site/PublicPage";
import { getPublicSite } from "@/lib/yvosSite";

export const dynamic = "force-dynamic";
export const metadata: Metadata = {
    title: "Pricing · YourVoiceOS",
    description: "Simple per-minute pricing for AI voice agents that speak Indian languages.",
};

export default async function PricingPage() {
    const site = await getPublicSite();
    if (!site?.pricing) notFound();
    return (
        <PublicPage site={site}>
            <div className="mx-auto mb-10 max-w-3xl text-center">
                <h1 className="text-balance text-3xl font-semibold tracking-tight sm:text-5xl">Simple, per-minute pricing</h1>
                <p className="mt-4 text-pretty text-muted-foreground sm:text-lg">
                    Human-sounding voice agents for less than the cost of one call-centre seat. Every plan includes speech
                    recognition, the AI brain, natural Indian voices and phone calling. No setup fee.
                </p>
            </div>
            <PricingTable email={site.email} gstPercent={site.gst_percent ?? 18} />
        </PublicPage>
    );
}

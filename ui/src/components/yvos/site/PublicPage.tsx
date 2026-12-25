import Link from "next/link";
import type { ReactNode } from "react";

import type { PublicSiteOut } from "@/client/types.gen";
import { BrandLogo } from "@/components/BrandLogo";
import { Button } from "@/components/ui/button";

/** Header and footer shared by the public YourVoiceOS pages. */
export function PublicPage({ site, children }: { site: PublicSiteOut; children: ReactNode }) {
    const seller = [site.company, site.address, site.gstin && `GSTIN ${site.gstin}`].filter(Boolean).join(" · ");
    return (
        <div className="min-h-svh bg-background text-foreground">
            <header className="border-b border-border/60">
                <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-3 px-4 sm:px-6">
                    <Link href="/" aria-label="YourVoiceOS home"><BrandLogo className="h-7" /></Link>
                    <div className="flex items-center gap-1 sm:gap-2">
                        <Button asChild variant="ghost" size="sm"><Link href="/auth/login">Sign in</Link></Button>
                        <Button asChild size="sm"><Link href="/auth/signup">Create account</Link></Button>
                    </div>
                </div>
            </header>
            <main className="mx-auto max-w-6xl px-4 py-12 sm:px-6 sm:py-16">{children}</main>
            <footer className="border-t border-border/60">
                <div className="mx-auto max-w-6xl space-y-3 px-4 py-8 text-sm text-muted-foreground sm:px-6">
                    <nav aria-label="Footer" className="flex flex-wrap gap-x-6 gap-y-2">
                        {site.pricing ? <Link className="hover:text-foreground" href="/pricing">Pricing</Link> : null}
                        <Link className="hover:text-foreground" href="/privacy">Privacy</Link>
                        <Link className="hover:text-foreground" href="/terms">Terms</Link>
                        {site.email ? <a className="hover:text-foreground" href={`mailto:${site.email}`}>{site.email}</a> : null}
                    </nav>
                    {seller ? <p>{seller}</p> : null}
                </div>
            </footer>
        </div>
    );
}

export function LegalPage({ site, title, updated, children }: {
    site: PublicSiteOut;
    title: string;
    updated: string;
    children: ReactNode;
}) {
    return (
        <PublicPage site={site}>
            <article className="mx-auto max-w-3xl space-y-8">
                <div>
                    <h1 className="text-3xl font-semibold tracking-tight">{title}</h1>
                    <p className="mt-2 text-sm text-muted-foreground">Last updated {updated}</p>
                </div>
                {children}
            </article>
        </PublicPage>
    );
}

export function LegalSection({ title, children }: { title: string; children: ReactNode }) {
    return (
        <section className="space-y-3 leading-7 text-muted-foreground [&_a]:text-foreground [&_a]:underline [&_a]:underline-offset-4 [&_li]:ml-5 [&_li]:list-disc [&_strong]:font-medium [&_strong]:text-foreground">
            <h2 className="text-lg font-semibold text-foreground">{title}</h2>
            {children}
        </section>
    );
}

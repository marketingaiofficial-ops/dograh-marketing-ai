import type { ReactNode } from "react";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

import { PageShell, type PageShellWidth } from "./PageShell";

/**
 * Shared layout for top-level pages; editors can use PageShell directly.
 * YourVoiceOS look: a full-width header band (mono eyebrow + title) above
 * the content column.
 */
export function PageLayout({ eyebrow, title, description, actions, width, children }: {
    /** Small uppercase label above the title, e.g. "build" or "manage". */
    eyebrow?: ReactNode;
    title: ReactNode;
    description?: ReactNode;
    actions?: ReactNode;
    /** Content measure; single-column forms read better narrow. */
    width?: PageShellWidth;
    children: ReactNode;
}) {
    return <div>
        <div className="border-b border-border/70 px-4 pb-5 pt-7 md:px-8">
            <div className="flex flex-wrap items-end justify-between gap-4">
                <div className="min-w-0 flex-1 basis-full sm:basis-64">
                    {eyebrow && <p className="label-mono">{eyebrow}</p>}
                    <h1 className="mt-1 text-2xl font-semibold tracking-tight">{title}</h1>
                    {description && <p className="mt-1.5 text-sm text-muted-foreground">{description}</p>}
                </div>
                {actions && <div className="flex max-w-full shrink-0 flex-wrap items-center gap-2">{actions}</div>}
            </div>
        </div>
        <PageShell width={width}>
            <div className="space-y-6">{children}</div>
        </PageShell>
    </div>;
}

/** A collection or settings section, with optional actions and search/filter controls. */
export function PageSection({ title, description, actions, toolbar, children }: {
    title: ReactNode;
    description?: ReactNode;
    actions?: ReactNode;
    toolbar?: ReactNode;
    children: ReactNode;
}) {
    return <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-4 space-y-0">
            <div className="min-w-0 space-y-1.5">
                <CardTitle className="text-base font-semibold tracking-tight">{title}</CardTitle>
                {description && <CardDescription>{description}</CardDescription>}
            </div>
            {actions && <div className="flex max-w-full shrink-0 flex-wrap items-center gap-2">{actions}</div>}
        </CardHeader>
        <CardContent className="space-y-4">
            {toolbar && <div>{toolbar}</div>}
            {children}
        </CardContent>
    </Card>;
}

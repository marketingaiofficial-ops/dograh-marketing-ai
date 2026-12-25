import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { HelpArticle } from "@/components/help/HelpArticle";
import { PageLayout, PageSection } from "@/components/layout/PageLayout";
import { findHelpPage, helpGroups } from "@/help/pages";

type Props = { params: Promise<{ slug?: string[] }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
    const page = findHelpPage((await params).slug?.join("/") ?? "");
    return { title: page ? `${page.title} · Help` : "Help" };
}

export default async function HelpRoute({ params }: Props) {
    const { slug } = await params;

    if (!slug?.length) {
        return (
            <PageLayout eyebrow="help" title="Help" description="Guides for building, testing and running your voice agents.">
                {helpGroups.map((group) => (
                    <PageSection key={group.title} title={group.title}>
                        <ul className="grid gap-x-8 gap-y-3 sm:grid-cols-2">
                            {group.pages.map((page) => (
                                <li key={page.slug}>
                                    <Link href={`/help/${page.slug}`} className="text-sm font-medium hover:underline">{page.title}</Link>
                                    <p className="text-sm text-muted-foreground">{page.description}</p>
                                </li>
                            ))}
                        </ul>
                    </PageSection>
                ))}
            </PageLayout>
        );
    }

    const page = findHelpPage(slug.join("/"));
    if (!page) notFound();

    return (
        <PageLayout
            eyebrow={<Link href="/help" className="hover:text-foreground">← all guides</Link>}
            title={page.title}
            description={page.description}
        >
            <HelpArticle html={page.html} />
        </PageLayout>
    );
}

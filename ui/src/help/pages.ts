import groups from "./pages.json";

/** Generated from docs/ by scripts/build-help-pages.py. */
export type HelpPage = { slug: string; title: string; description: string; html: string };

export const helpGroups: { title: string; pages: HelpPage[] }[] = groups;

export function findHelpPage(slug: string): HelpPage | undefined {
    return helpGroups.flatMap((group) => group.pages).find((page) => page.slug === slug);
}

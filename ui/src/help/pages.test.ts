import { execSync } from "node:child_process";

import { describe, expect, it } from "vitest";

import * as documentation from "@/constants/documentation";
import { metadataWithOurName, ourGuideUrl, withOurName } from "@/lib/ourName";

import { withApiAddress } from "./apiAddress";
import { findHelpPage, helpGroups } from "./pages";

const pages = helpGroups.flatMap((group) => group.pages);

/** Whether a /help address opens an existing guide and, if given, its section. */
function opens(address: string): boolean {
    const [path, section] = address.replace(/^\/help\/?/, "").split("#");
    if (!path) return true;
    const page = findHelpPage(path);
    return !!page && (!section || page.html.includes(`id="${section}"`));
}

describe("help pages", () => {
    it("have unique addresses and never name the upstream project", () => {
        expect(new Set(pages.map((page) => page.slug)).size).toBe(pages.length);
        for (const page of pages) {
            expect(JSON.stringify(page), page.slug).not.toMatch(/dograh/i);
        }
    });

    it("only link to guides and sections that exist", () => {
        const broken = pages.flatMap((page) =>
            [...page.html.matchAll(/href="(\/help[^"]*|#[^"]*)"/g)]
                .map(([, href]) => (href.startsWith("#") ? `/help/${page.slug}${href}` : href))
                .filter((href) => !opens(href)));
        expect(broken).toEqual([]);
    });

    it("cover every help link in the dashboard", () => {
        const constants = Object.values(documentation).flatMap((value) =>
            typeof value === "string" ? [value] : Object.values(value));
        const inline = execSync(
            "grep -rhoE '[\"`](/help|\\$\\{DOCS_BASE\\})/[a-z0-9/#-]+[\"`]' src --include=*.tsx --include=*.ts --exclude=*.test.* --exclude=ourName.ts",
            { encoding: "utf8" },
        ).trim().split("\n").map((link) => link.slice(1, -1).replace("${DOCS_BASE}", "/help"));
        expect(inline.length).toBeGreaterThan(10);
        expect([...constants, ...inline].filter((link) => !opens(link))).toEqual([]);
    });

    it("cover every guide the backend links to", () => {
        const links = execSync(
            "grep -rhoE 'https://docs\\.dograh\\.com/(integrations|voice-agent|configurations)[a-z0-9/#-]*' ../api/services --include=*.py",
            { encoding: "utf8" },
        ).trim().split("\n");
        expect(links.map(ourGuideUrl).filter((link) => !opens(link))).toEqual([]);
    });

    it("show this installation's own API address in examples", () => {
        const html = "https://__API_HOST__/api wss://__API_HOST__/ws";
        expect(withApiAddress(html, "https://voice.example.com/")).toBe("https://voice.example.com/api wss://voice.example.com/ws");
        expect(withApiAddress(html, "http://localhost:8000")).toBe("http://localhost:8000/api ws://localhost:8000/ws");
    });
});

describe("our name in backend text", () => {
    it("renames the product and its hosted pages", () => {
        expect(withOurName("Please add credits at app.dograh.com or change providers in Models configurations."))
            .toBe("Please add credits on the Billing page or change providers in Models configurations.");
        expect(withOurName("Please sign up on app.dograh.com to create a new service key and set up in your model configurations."))
            .toBe("Please add credits on the Billing page or choose other models in your model configurations.");
        expect(withOurName("Dograh guide: https://docs.dograh.com/integrations/telephony/dograh-sip"))
            .toBe("YourVoiceOS guide: /help/integrations/telephony/sip");
    });

    it("leaves technical values and other links alone", () => {
        expect(metadataWithOurName({ name: "dograh_token", docs_url: "https://docs.speechify.ai", on: true, n: null, text: ["Dograh"] }))
            .toEqual({ name: "dograh_token", docs_url: "https://docs.speechify.ai", on: true, n: null, text: ["YourVoiceOS"] });
    });
});

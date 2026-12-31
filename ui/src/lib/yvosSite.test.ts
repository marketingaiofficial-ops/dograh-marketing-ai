import { beforeEach, expect, it, vi } from "vitest";

let host = "";
vi.mock("next/headers", () => ({ headers: async () => new Headers({ host }) }));
vi.mock("@/lib/apiClient", () => ({ getServerBackendUrl: () => "http://api" }));
vi.mock("react", async (real) => ({ ...(await real<typeof import("react")>()), cache: (f: unknown) => f }));

import { getPublicSite, publicPageMetadata } from "./yvosSite";

let site: object;
beforeEach(() => {
    host = "voice.ours.com";
    site = { enabled: true, pricing: false };
    vi.stubGlobal("fetch", async (url: string) =>
        Response.json(url.includes("/branding") ? { brand_name: url.includes("host=app.theirs.com") ? "Theirs" : null } : site),
    );
});

it("shows our pages on our address", async () => {
    expect(await getPublicSite()).toEqual(site);
    expect((await publicPageMetadata("Terms of service")).title).toBe("Terms of service · YourVoiceOS");
});

it("has no such pages, and no name of ours, on a customer's address", async () => {
    host = "app.theirs.com:443";
    expect(await getPublicSite()).toBeNull();
    expect((await publicPageMetadata("Terms of service")).title).toBe("Page not found");
});

it("keeps our name out of the tab while a page is switched off", async () => {
    expect((await publicPageMetadata("Pricing", "", true)).title).toBe("Page not found");
    site = { enabled: false };
    expect((await publicPageMetadata("Privacy notice")).title).toBe("Page not found");
});

it("still shows our pages when the brand cannot be read", async () => {
    vi.stubGlobal("fetch", async (url: string) => {
        if (url.includes("/branding")) throw new Error("down");
        return Response.json(site);
    });
    expect(await getPublicSite()).toEqual(site);
});

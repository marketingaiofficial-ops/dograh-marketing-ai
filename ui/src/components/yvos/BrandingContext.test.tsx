import { act, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { BrandLogo } from "@/components/BrandLogo";

import { BrandFooter, BrandingProvider, notifyBrandingChanged } from "./BrandingContext";

const mocks = vi.hoisted(() => ({ mine: vi.fn(), host: vi.fn(), user: null as { id: number } | null }));

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ user: mocks.user, loading: false }) }));
vi.mock("@/client/sdk.gen", () => ({
    getBrandingApiV1YvosBrandingGet: mocks.mine,
    publicBrandingApiV1PublicYvosBrandingGet: mocks.host,
}));

const ACME = {
    white_label_enabled: true, brand_name: "Acme Voice", primary_color: "#1a73e8", logo_url: "https://acme.in/logo.png",
    support_email: "help@acme.in", privacy_url: "https://acme.in/privacy", terms_url: "https://acme.in/terms", hide_powered_by: false,
};
const show = () => render(<BrandingProvider><BrandLogo /><BrandFooter /></BrandingProvider>);
const css = () => document.querySelector("style[data-yvos-brand]")?.textContent ?? "";

describe("the brand across the app", () => {
    beforeEach(() => {
        vi.clearAllMocks();
        document.title = "Settings · YourVoiceOS";
        mocks.user = { id: 1 };
    });

    it("dresses the app in the workspace's brand", async () => {
        mocks.mine.mockResolvedValue({ data: ACME });
        const { unmount } = show();
        expect(await screen.findByText("Acme Voice")).toBeTruthy();
        expect(screen.getByAltText("Acme Voice").getAttribute("src")).toBe(ACME.logo_url);
        expect(screen.queryByText("YourVoiceOS")).toBeNull();
        expect(css()).toContain("--primary:");
        expect(screen.getByText("Privacy").getAttribute("href")).toBe(ACME.privacy_url);
        expect(screen.getByText("Powered by YourVoiceOS")).toBeTruthy();
        expect(document.title).toBe("Settings · Acme Voice");
        act(() => { document.title = "Calls · YourVoiceOS"; });
        await waitFor(() => expect(document.title).toBe("Calls · Acme Voice"));
        mocks.mine.mockResolvedValue({ data: { ...ACME, brand_name: null } });
        act(() => notifyBrandingChanged());
        await waitFor(() => expect(document.title).toBe("Calls · YourVoiceOS"));
        unmount();
    });

    it("shows our own brand while white-label is off, even with a saved brand", async () => {
        mocks.mine.mockResolvedValue({ data: { ...ACME, white_label_enabled: false } });
        show();
        await waitFor(() => expect(screen.getByText("YourVoiceOS").closest(".invisible")).toBeNull());
        expect(screen.queryByText("Acme Voice")).toBeNull();
        expect(css()).toBe("");
        expect(document.title).toBe("Settings · YourVoiceOS");
    });

    it("uses the domain's brand before sign-in and can hide powered by", async () => {
        mocks.user = null;
        mocks.host.mockResolvedValue({ data: { ...ACME, white_label_enabled: false, hide_powered_by: true } });
        show();
        expect(await screen.findByText("Acme Voice")).toBeTruthy();
        expect(screen.queryByText(/Powered by/)).toBeNull();
    });

    it("falls back to ours when the lookup fails, and refreshes after a change", async () => {
        mocks.mine.mockRejectedValueOnce(new Error("offline"));
        show();
        await waitFor(() => expect(screen.getByText("YourVoiceOS").closest(".invisible")).toBeNull());
        mocks.mine.mockResolvedValue({ data: ACME });
        act(() => notifyBrandingChanged());
        expect(await screen.findByText("Acme Voice")).toBeTruthy();
    });
});

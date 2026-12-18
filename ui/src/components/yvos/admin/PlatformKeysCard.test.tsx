import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PlatformKeysCard } from "./PlatformKeysCard";

const mocks = vi.hoisted(() => ({
    keys: vi.fn(),
    sources: vi.fn(),
    share: vi.fn(),
    unshare: vi.fn(),
    pays: vi.fn(),
}));

vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock("@/client/sdk.gen", () => ({
    adminCustomerPlatformKeysApiV1YvosAdminCustomersOrganizationIdPlatformKeysGet: mocks.keys,
    adminPlatformKeySourcesApiV1YvosAdminPlatformKeysSourcesGet: mocks.sources,
    adminSharePlatformKeysApiV1YvosAdminCustomersOrganizationIdPlatformKeysPost: mocks.share,
    adminUnsharePlatformKeyApiV1YvosAdminCustomersOrganizationIdPlatformKeysSourceUuidDelete: mocks.unshare,
    adminSetPlatformPaysApiV1YvosAdminCustomersOrganizationIdProviderCostsPut: mocks.pays,
}));

describe("platform keys card", () => {
    beforeEach(() => {
        vi.clearAllMocks();
        mocks.keys.mockResolvedValue({
            data: {
                platform_pays_providers: true,
                shared: [{ source_connection_uuid: "s1", connection_uuid: "c1", name: "Sarvam (platform)", provider: "sarvam", is_active: true }],
            },
        });
        mocks.sources.mockResolvedValue({
            data: [
                { uuid: "s1", name: "Sarvam", provider: "sarvam", configured_credentials: ["api_key"] },
                { uuid: "s2", name: "Gemini", provider: "google", configured_credentials: ["api_key"] },
            ],
        });
        mocks.share.mockResolvedValue({ data: { shared: 1, default_setup_uuid: null } });
    });

    it("lists shared keys and offers only the ones not shared yet", async () => {
        render(<PlatformKeysCard orgId={7} />);
        expect(await screen.findByText("Sarvam (platform)")).toBeTruthy();
        expect(screen.getByLabelText("Gemini")).toBeTruthy();
        expect(screen.queryByLabelText("Sarvam")).toBeNull();
    });

    it("shares the picked keys with the customer", async () => {
        render(<PlatformKeysCard orgId={7} />);
        fireEvent.click(await screen.findByLabelText("Gemini"));
        fireEvent.click(screen.getByRole("button", { name: /Share 1 key/ }));
        await waitFor(() =>
            expect(mocks.share).toHaveBeenCalledWith({
                path: { organization_id: 7 },
                body: { connection_uuids: ["s2"], copy_default_setup: true },
            }),
        );
    });
});

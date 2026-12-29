import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { BrandingSection } from "./BrandingSection";

const mocks = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn(), check: vi.fn() }));

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ user: { id: 1 }, loading: false }) }));
vi.mock("@/context/AccessContext", () => ({ useAccess: () => ({ can: () => true }) }));
vi.mock("@/client/sdk.gen", () => ({
    getBrandingApiV1YvosBrandingGet: mocks.get,
    putBrandingApiV1YvosBrandingPut: mocks.put,
    checkBrandingDomainApiV1YvosBrandingDomainCheckGet: mocks.check,
}));

describe("white-label settings card", () => {
    beforeEach(() => vi.clearAllMocks());

    it("stays hidden until the platform admin turns white-label on", async () => {
        mocks.get.mockResolvedValue({ data: { white_label_enabled: false, brand_name: "Old" } });
        const { container } = render(<BrandingSection />);
        await waitFor(() => expect(mocks.get).toHaveBeenCalled());
        expect(container.textContent).toBe("");
    });

    it("shows the form once white-label is on", async () => {
        mocks.get.mockResolvedValue({ data: { white_label_enabled: true, brand_name: "Acme Voice" } });
        render(<BrandingSection />);
        expect(await screen.findByText("Brand")).toBeTruthy();
        expect((screen.getByLabelText("Brand name") as HTMLInputElement).value).toBe("Acme Voice");
    });

    it("saves the brand, then shows how to connect the saved domain", async () => {
        const saved = { white_label_enabled: true, brand_name: "Acme Voice", custom_domain: "app.acme.in" };
        mocks.get.mockResolvedValue({ data: { white_label_enabled: true } });
        mocks.put.mockResolvedValue({ data: saved });
        mocks.check.mockResolvedValue({ data: { domain: "app.acme.in", status: "not_found" } });
        render(<BrandingSection />);
        fireEvent.change(await screen.findByLabelText("Terms link"), { target: { value: "https://acme.in/terms" } });
        fireEvent.change(screen.getByLabelText("Custom domain (optional)"), { target: { value: "app.acme.in" } });
        expect(screen.queryByText("Connect your domain")).toBeNull();
        fireEvent.click(screen.getByRole("button", { name: "Save brand" }));
        expect(await screen.findByText("Connect your domain")).toBeTruthy();
        expect(mocks.put.mock.calls[0][0].body).toMatchObject({ terms_url: "https://acme.in/terms", custom_domain: "app.acme.in" });
        fireEvent.click(screen.getByRole("button", { name: "Check domain" }));
        expect((await screen.findByRole("status")).textContent).toContain("cannot find this domain");
    });
});

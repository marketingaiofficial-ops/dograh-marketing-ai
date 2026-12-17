import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { BrandingSection } from "./BrandingSection";

const mocks = vi.hoisted(() => ({ get: vi.fn() }));

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ user: { id: 1 }, loading: false }) }));
vi.mock("@/context/AccessContext", () => ({ useAccess: () => ({ can: () => true }) }));
vi.mock("@/client/sdk.gen", () => ({
    getBrandingApiV1YvosBrandingGet: mocks.get,
    putBrandingApiV1YvosBrandingPut: vi.fn(),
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
        expect(await screen.findByText("White-label")).toBeTruthy();
        expect((screen.getByLabelText("Brand name") as HTMLInputElement).value).toBe("Acme Voice");
    });
});

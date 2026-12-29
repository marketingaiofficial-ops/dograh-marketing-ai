import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { WorkspaceDetailOut } from "@/client/types.gen";

import { WhiteLabelTab } from "./WhiteLabelTab";

const mocks = vi.hoisted(() => ({ put: vi.fn(), check: vi.fn() }));
vi.mock("@/lib/auth", () => ({ useAuth: () => ({ user: null, loading: false }) }));
vi.mock("@/client/sdk.gen", () => ({
    adminPutBrandingApiV1YvosAdminCustomersOrganizationIdBrandingPut: mocks.put,
    adminCheckDomainApiV1YvosAdminCustomersOrganizationIdBrandingDomainCheckGet: mocks.check,
}));

const detail = (branding = {}) => ({ organization_id: 7, deleted: false, branding: { white_label_enabled: false, hide_powered_by: false, ...branding } }) as unknown as WorkspaceDetailOut;

describe("White label tab of one customer", () => {
    beforeEach(() => vi.clearAllMocks());

    it("saves the brand for that customer", async () => {
        const saved = detail({ brand_name: "Acme Voice", terms_url: "https://acme.in/terms" });
        mocks.put.mockResolvedValue({ data: saved });
        const onSaved = vi.fn();
        render(<WhiteLabelTab detail={detail()} onSaved={onSaved} onToggle={vi.fn()} />);
        const save = screen.getByRole("button", { name: "Save brand" }) as HTMLButtonElement;
        expect(save.disabled).toBe(true);
        fireEvent.change(screen.getByLabelText("Brand name"), { target: { value: "Acme Voice" } });
        fireEvent.change(screen.getByLabelText("Terms link"), { target: { value: "https://acme.in/terms" } });
        fireEvent.click(save);
        await waitFor(() => expect(onSaved).toHaveBeenCalledWith(saved));
        expect(mocks.put.mock.calls[0][0]).toMatchObject({
            path: { organization_id: 7 },
            body: { brand_name: "Acme Voice", terms_url: "https://acme.in/terms", custom_domain: null },
        });
    });

    it("turns white-label on", () => {
        const onToggle = vi.fn().mockResolvedValue(undefined);
        render(<WhiteLabelTab detail={detail()} onSaved={vi.fn()} onToggle={onToggle} />);
        fireEvent.click(screen.getByRole("switch", { name: "White-label" }));
        expect(onToggle).toHaveBeenCalledWith(true);
    });

    it("shows the domain steps only for a saved domain, and the check result", async () => {
        const { rerender } = render(<WhiteLabelTab detail={detail()} onSaved={vi.fn()} onToggle={vi.fn()} />);
        expect(screen.queryByText("Connect their domain")).toBeNull();
        rerender(<WhiteLabelTab detail={detail({ custom_domain: "app.acme.in" })} onSaved={vi.fn()} onToggle={vi.fn()} />);
        mocks.check.mockResolvedValue({ data: { domain: "app.acme.in", status: "not_found" } });
        fireEvent.click(screen.getByRole("button", { name: "Check domain" }));
        expect((await screen.findByRole("status")).textContent).toContain("cannot find this domain");
    });
});

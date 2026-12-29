import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { PlanOut, WorkspaceDetailOut } from "@/client/types.gen";

import { CustomerTermsCard } from "./CustomerTermsCard";

const mocks = vi.hoisted(() => ({ save: vi.fn() }));
vi.mock("@/client/sdk.gen", () => ({ adminSetCustomerTermsApiV1YvosAdminCustomersOrganizationIdTermsPut: mocks.save }));

const detail = {
    organization_id: 2,
    billing: { enabled: true, paused: false },
    own_price_paise: null,
    call_limit: null,
    default_call_limit: 10,
} as unknown as WorkspaceDetailOut;
const plan = { id: 1, name: "Standard", price_per_minute_paise: 650 } as PlanOut;

const price = () => screen.getByLabelText(/Price per minute/) as HTMLInputElement;
const limit = () => screen.getByLabelText(/Calls at the same time/) as HTMLInputElement;
const save = () => screen.getByRole("button", { name: "Save" }) as HTMLButtonElement;

describe("own price and call limit", () => {
    beforeEach(() => vi.clearAllMocks());

    it("shows the usual ones and saves what was agreed", async () => {
        const saved = { ...detail, own_price_paise: 350, call_limit: 25 };
        mocks.save.mockResolvedValue({ data: saved });
        const onSaved = vi.fn();
        render(<CustomerTermsCard detail={detail} plan={plan} onSaved={onSaved} />);
        expect(screen.getByText(/Usual price on Standard: ₹6.50\/min/)).toBeTruthy();
        expect(screen.getByText("Usual limit: 10")).toBeTruthy();
        expect(save().disabled).toBe(true);
        fireEvent.change(price(), { target: { value: "3.50" } });
        fireEvent.change(limit(), { target: { value: "25" } });
        fireEvent.click(save());
        await waitFor(() => expect(onSaved).toHaveBeenCalledWith(saved));
        expect(mocks.save).toHaveBeenCalledWith({ path: { organization_id: 2 }, body: { own_price_paise: 350, call_limit: 25 } });
    });

    it("goes back to the usual when the boxes are emptied", async () => {
        mocks.save.mockResolvedValue({ data: detail });
        render(<CustomerTermsCard detail={{ ...detail, own_price_paise: 350, call_limit: 25 }} plan={plan} onSaved={vi.fn()} />);
        expect(price().value).toBe("3.5");
        fireEvent.change(price(), { target: { value: "" } });
        fireEvent.change(limit(), { target: { value: "" } });
        fireEvent.click(save());
        await waitFor(() => expect(mocks.save).toHaveBeenCalledWith(expect.objectContaining({ body: { own_price_paise: null, call_limit: null } })));
    });

    it("refuses what is not a price or a limit, and a price without billing", () => {
        const { unmount } = render(<CustomerTermsCard detail={detail} plan={plan} onSaved={vi.fn()} />);
        for (const bad of ["-1", "abc", "1.234", "100001"]) {
            fireEvent.change(price(), { target: { value: bad } });
            expect(save().disabled).toBe(true);
        }
        fireEvent.change(price(), { target: { value: "" } });
        for (const bad of ["0", "1.5", "1001"]) {
            fireEvent.change(limit(), { target: { value: bad } });
            expect(save().disabled).toBe(true);
        }
        unmount();
        render(<CustomerTermsCard detail={{ ...detail, billing: { enabled: false } } as WorkspaceDetailOut} onSaved={vi.fn()} />);
        expect(price().disabled).toBe(true);
        expect(limit().disabled).toBe(false);
    });
});

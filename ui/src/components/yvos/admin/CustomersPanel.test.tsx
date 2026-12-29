import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { CustomerActionDialog, CustomersPanel } from "./CustomersPanel";

const mocks = vi.hoisted(() => ({ customers: vi.fn(), plans: vi.fn(), adjust: vi.fn(), white: vi.fn() }));

vi.mock("@/lib/auth", () => {
    const auth = { user: { id: 1 }, loading: false };
    return { useAuth: () => auth };
});
vi.mock("@/client/sdk.gen", () => ({
    adminListCustomersApiV1YvosAdminCustomersGet: mocks.customers,
    adminListPlansApiV1YvosAdminPlansGet: mocks.plans,
    adminAdjustBalanceApiV1YvosAdminCustomersOrganizationIdAdjustPost: mocks.adjust,
    adminSetWhiteLabelApiV1YvosAdminCustomersOrganizationIdWhiteLabelPut: mocks.white,
}));

const base = { members: 1, billing_enabled: false, calls_this_period: 0, seconds_this_period: 0 };
const customers = [
    { ...base, organization_id: 1, name: "Good Clinic", calls_this_period: 3, seconds_this_period: 180.4 },
    { ...base, organization_id: 2, name: "Blocked Shop", suspended: true },
    { ...base, organization_id: 3, name: "Gone Ltd", deleted: true },
];

describe("customers list", () => {
    beforeEach(() => {
        vi.clearAllMocks();
        mocks.customers.mockResolvedValue({ data: customers });
        mocks.plans.mockResolvedValue({ data: [] });
    });

    it("hides deleted workspaces until asked, and shows real call time", async () => {
        render(<CustomersPanel showPlans={false} />);
        expect(await screen.findByText("Good Clinic")).toBeTruthy();
        expect(screen.getByText(/3 calls · 3 min/)).toBeTruthy();
        expect(screen.queryByText("Gone Ltd")).toBeNull();
        fireEvent.change(screen.getByLabelText("Show"), { target: { value: "deleted" } });
        expect(screen.getByText("Gone Ltd")).toBeTruthy();
        expect(screen.queryByText("Good Clinic")).toBeNull();
    });

    it("opens on the filter from the link and ignores an unknown one", async () => {
        const { unmount } = render(<CustomersPanel showPlans={false} initialFilter="suspended" />);
        expect(await screen.findByText("Blocked Shop")).toBeTruthy();
        expect(screen.queryByText("Good Clinic")).toBeNull();
        unmount();
        render(<CustomersPanel showPlans={false} initialFilter="nonsense" />);
        expect(await screen.findByText("Good Clinic")).toBeTruthy();
    });

    it("gives white label to one customer from the list, and not when that fails", async () => {
        render(<CustomersPanel showPlans={false} />);
        const give = await screen.findByRole("button", { name: "Give white label to Good Clinic" });
        mocks.white.mockResolvedValueOnce({ error: { detail: "No" } });
        fireEvent.click(give);
        await waitFor(() => expect((give as HTMLButtonElement).disabled).toBe(false));
        expect(screen.queryByRole("button", { name: "Remove white label from Good Clinic" })).toBeNull();
        mocks.white.mockResolvedValueOnce({ data: {} });
        fireEvent.click(give);
        expect(await screen.findByRole("button", { name: "Remove white label from Good Clinic" })).toBeTruthy();
        expect(mocks.white).toHaveBeenLastCalledWith({ path: { organization_id: 1 }, body: { enabled: true } });
    });

    it("does not save an amount that is not a number", async () => {
        mocks.adjust.mockResolvedValue({ data: {} });
        const done = vi.fn().mockResolvedValue(undefined);
        render(<CustomerActionDialog action={{ kind: "adjust", customer: customers[0] }} plans={[]} onClose={vi.fn()} onDone={done} />);
        const save = screen.getByRole("button", { name: "Save" }) as HTMLButtonElement;
        fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: "gift" } });
        for (const bad of ["-", "1-2", "1.2.3"]) {
            fireEvent.change(screen.getByLabelText(/Amount/), { target: { value: bad } });
            expect(save.disabled).toBe(true);
        }
        fireEvent.change(screen.getByLabelText(/Amount/), { target: { value: "-12.5" } });
        fireEvent.click(save);
        await waitFor(() => expect(mocks.adjust).toHaveBeenCalledWith(expect.objectContaining({ body: { amount_paise: -1250, note: "gift" } })));
    });
});

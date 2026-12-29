import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import AdminCallsPage from "@/app/admin/calls/page";
import { callTypeLabel } from "@/components/yvos/format";

const mocks = vi.hoisted(() => ({ calls: vi.fn(), customers: vi.fn(), params: new URLSearchParams() }));

vi.mock("next/navigation", () => ({ useSearchParams: () => mocks.params }));
vi.mock("@/client/sdk.gen", () => ({
    adminCallsApiV1YvosAdminCallsGet: mocks.calls,
    adminListCustomersApiV1YvosAdminCustomersGet: mocks.customers,
}));
vi.mock("@/components/MediaPreviewDialog", () => ({
    MediaPreviewDialog: () => ({ openPreview: vi.fn(), dialog: null }),
    MediaPreviewButton: ({ recordingUrl }: { recordingUrl?: string | null }) => (recordingUrl ? <button>Play</button> : null),
}));

const call = {
    id: 7,
    workflow_id: 3,
    agent: "Front desk",
    organization_id: 2,
    organization_name: "Sharma Dental",
    mode: "vobiz",
    call_type: "inbound",
    is_completed: true,
    seconds: 65.4,
    phone_number: "+911234567890",
    outcome: "booked",
    recording_url: "recordings/7.wav",
    created_at: "2026-12-28T10:00:00Z",
    charged_paise: 704,
};

const lastQuery = () => mocks.calls.mock.calls.at(-1)?.[0].query;

describe("admin calls page", () => {
    beforeEach(() => {
        vi.clearAllMocks();
        mocks.params = new URLSearchParams();
        mocks.calls.mockResolvedValue({ data: { calls: [call], total: 120 } });
        mocks.customers.mockResolvedValue({ data: [{ organization_id: 2, name: "Sharma Dental" }] });
    });

    it("shows whose call it was, what it cost them and the recording", async () => {
        render(<AdminCallsPage />);
        const link = await screen.findByRole("link", { name: "Sharma Dental" });
        expect(link.getAttribute("href")).toBe("/admin/customers/2");
        expect(screen.getByText("Phone call · inbound")).toBeTruthy();
        expect(screen.getByText("1 min 5 s")).toBeTruthy();
        expect(screen.getByText("₹7.04")).toBeTruthy();
        expect(screen.getByRole("button", { name: "Play" })).toBeTruthy();
        expect(lastQuery().timezone).toBeTruthy();
    });

    it("opens on one customer from a link, and a new filter goes back to the first page", async () => {
        mocks.params = new URLSearchParams("customer=2");
        render(<AdminCallsPage />);
        await screen.findByText("Front desk");
        expect(lastQuery().organization_id).toBe(2);
        fireEvent.click(screen.getByRole("button", { name: "Next" }));
        await waitFor(() => expect(lastQuery().offset).toBe(50));
        fireEvent.change(screen.getByLabelText("Type"), { target: { value: "chat" } });
        await waitFor(() => expect(lastQuery()).toMatchObject({ offset: 0, channel: "chat", organization_id: 2 }));
    });

    it("says so when the calls cannot be loaded", async () => {
        mocks.calls.mockResolvedValue({ error: { detail: "End date is before start date." } });
        render(<AdminCallsPage />);
        expect(await screen.findByText("End date is before start date.")).toBeTruthy();
    });

    it("names call types in plain words", () => {
        expect(callTypeLabel("smallwebrtc", "outbound")).toBe("Web call");
        expect(callTypeLabel("textchat")).toBe("Text chat");
        expect(callTypeLabel("twilio", "outbound")).toBe("Phone call · outbound");
        expect(callTypeLabel(null)).toBe("-");
    });
});

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import CallRecordingsList, { formatCallDuration } from "./CallRecordingsList";

const mocks = vi.hoisted(() => ({
    auth: { user: { id: "user" } as { id: string } | null, loading: false },
    list: vi.fn(), signed: vi.fn(), download: vi.fn(), toastError: vi.fn(),
}));
vi.mock("@/lib/auth", () => ({ useAuth: () => mocks.auth }));
vi.mock("@/hooks/useOrganizationTimezone", () => ({ useOrganizationTimezone: () => "UTC" }));
vi.mock("@/client/sdk.gen", () => ({ getUsageHistoryApiV1OrganizationsUsageRunsGet: mocks.list }));
vi.mock("@/lib/files", () => ({ getSignedUrl: mocks.signed, downloadFile: mocks.download }));
vi.mock("@/components/CallTypeCell", () => ({ CallTypeCell: () => <span>call-type</span> }));
vi.mock("next/link", () => ({
    default: ({ href, children, ...rest }: { href: string; children: ReactNode }) => <a href={href} {...rest}>{children}</a>,
}));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: mocks.toastError } }));

const withRecording = {
    id: 52, workflow_id: 2, workflow_name: "Restaurant booking", name: "run", created_at: "2026-12-09T10:00:00Z",
    dograh_token_usage: 0, call_duration_seconds: 75, recording_url: "recordings/52.wav", transcript_url: "t/52.txt",
    call_type: "outbound", called_number: "+919800000000", caller_number: "+918000000000", mode: "vobiz", disposition: "XFER",
};
const withoutRecording = {
    ...withRecording, id: 51, recording_url: null, call_duration_seconds: 0, call_type: "inbound",
    caller_number: "+917000000000", disposition: null,
};

beforeEach(() => {
    vi.clearAllMocks();
    mocks.auth.user = { id: "user" };
    mocks.auth.loading = false;
    mocks.list.mockResolvedValue({
        data: { runs: [withRecording, withoutRecording], total_count: 2, total_pages: 1, page: 1, limit: 25 },
    });
    mocks.signed.mockResolvedValue("http://127.0.0.1:9000/signed/52.wav");
    vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
});

describe("formatCallDuration", () => {
    it("formats seconds and minutes", () => {
        expect(formatCallDuration(0)).toBe("0s");
        expect(formatCallDuration(45)).toBe("45s");
        expect(formatCallDuration(120)).toBe("2m");
        expect(formatCallDuration(75.4)).toBe("1m 15s");
        expect(formatCallDuration(null)).toBe("0s");
    });
});

describe("CallRecordingsList", () => {
    it("waits for authentication before fetching", async () => {
        mocks.auth.loading = true;
        const { rerender } = render(<CallRecordingsList />);
        await new Promise((resolve) => setTimeout(resolve, 50));
        expect(mocks.list).not.toHaveBeenCalled();
        mocks.auth.loading = false;
        rerender(<CallRecordingsList />);
        expect(await screen.findAllByText("Restaurant booking")).toHaveLength(2);
    });

    it("lists calls newest first with number, duration and the right controls", async () => {
        render(<CallRecordingsList />);
        await screen.findAllByText("Restaurant booking");
        expect(mocks.list).toHaveBeenCalledWith({ query: { page: 1, limit: 25, sort_order: "desc" } });
        expect(screen.getByText("2 calls, newest first")).toBeTruthy();
        expect(screen.getByText("+919800000000")).toBeTruthy();
        expect(screen.getByText("+917000000000")).toBeTruthy();
        expect(screen.getByText("1m 15s")).toBeTruthy();
        expect(screen.getByLabelText("Play recording of call 52")).toBeTruthy();
        expect(screen.queryByLabelText("Play recording of call 51")).toBeNull();
        expect(screen.getByText("No recording")).toBeTruthy();
        expect(screen.getByLabelText("Open call 52").getAttribute("href")).toBe("/workflow/2/run/52");
    });

    it("plays a recording through a signed URL", async () => {
        render(<CallRecordingsList />);
        fireEvent.click(await screen.findByLabelText("Play recording of call 52"));
        await waitFor(() => expect(mocks.signed).toHaveBeenCalledWith("recordings/52.wav"));
        const audio = await screen.findByLabelText("Recording of call 52");
        expect(audio.getAttribute("src")).toBe("http://127.0.0.1:9000/signed/52.wav");
    });

    it("tells the user when a recording cannot be loaded", async () => {
        mocks.signed.mockResolvedValue(null);
        render(<CallRecordingsList />);
        fireEvent.click(await screen.findByLabelText("Play recording of call 52"));
        await waitFor(() => expect(mocks.toastError).toHaveBeenCalledWith("Could not load this recording."));
        expect(screen.queryByLabelText("Recording of call 52")).toBeNull();
    });

    it("downloads a recording", async () => {
        render(<CallRecordingsList />);
        fireEvent.click(await screen.findByLabelText("Download recording of call 52"));
        expect(mocks.download).toHaveBeenCalledWith("recordings/52.wav");
    });

    it("shows an error from the API", async () => {
        mocks.list.mockResolvedValue({ error: { detail: "No organization selected" } });
        render(<CallRecordingsList />);
        expect((await screen.findByRole("alert")).textContent).toContain("No organization selected");
    });

    it("pages through calls", async () => {
        mocks.list.mockResolvedValue({
            data: { runs: [withRecording], total_count: 30, total_pages: 2, page: 1, limit: 25 },
        });
        render(<CallRecordingsList />);
        await screen.findByText("Restaurant booking");
        fireEvent.click(screen.getByText("Next"));
        await waitFor(() => expect(mocks.list).toHaveBeenLastCalledWith({ query: { page: 2, limit: 25, sort_order: "desc" } }));
    });

    it("shows an empty state", async () => {
        mocks.list.mockResolvedValue({ data: { runs: [], total_count: 0, total_pages: 0, page: 1, limit: 25 } });
        render(<CallRecordingsList />);
        expect(await screen.findByText("No calls yet.")).toBeTruthy();
    });
});

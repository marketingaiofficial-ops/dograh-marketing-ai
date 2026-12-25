import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { WorkflowTable } from "../WorkflowTable";

const state = vi.hoisted(() => ({ canWrite: true }));

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }) }));
vi.mock("@/hooks/useOrganizationTimezone", () => ({ useOrganizationTimezone: () => "UTC" }));
vi.mock("@/context/AccessContext", () => ({
    useAccess: () => ({ ready: true, can: () => state.canWrite }),
}));
vi.mock("@/client/sdk.gen", () => ({
    moveWorkflowToFolderApiV1WorkflowWorkflowIdFolderPut: vi.fn(),
    updateWorkflowStatusApiV1WorkflowWorkflowIdStatusPut: vi.fn(),
}));

const workflows = [{ id: 1, name: "Aria", status: "active", created_at: "2026-12-01T00:00:00Z", total_runs: 3 }];

describe("WorkflowTable by role", () => {
    beforeEach(() => {
        state.canWrite = true;
    });

    it("gives Admins and Developers Edit, Move and Archive", () => {
        render(<WorkflowTable workflows={workflows} showArchived={false} folders={[]} />);
        expect(screen.getByRole("button", { name: /Edit/ })).toBeTruthy();
        expect(screen.getByRole("button", { name: /Move/ })).toBeTruthy();
        expect(screen.getByRole("button", { name: /Archive/ })).toBeTruthy();
    });

    it("gives Members only View", () => {
        state.canWrite = false;
        render(<WorkflowTable workflows={workflows} showArchived={false} folders={[]} />);
        expect(screen.getByRole("button", { name: /^View$/ })).toBeTruthy();
        expect(screen.getByRole("link", { name: "View Aria" })).toBeTruthy();
        expect(screen.queryByRole("button", { name: /Edit/ })).toBeNull();
        expect(screen.queryByRole("button", { name: /Move/ })).toBeNull();
        expect(screen.queryByRole("button", { name: /Archive/ })).toBeNull();
    });
});

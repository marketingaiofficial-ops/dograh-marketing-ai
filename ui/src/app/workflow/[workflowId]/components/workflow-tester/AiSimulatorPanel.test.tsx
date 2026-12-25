import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const sdk = vi.hoisted(() => ({
    list: vi.fn(), create: vi.fn(), update: vi.fn(), remove: vi.fn(),
    next: vi.fn(), evaluate: vi.fn(), start: vi.fn(), append: vi.fn(), end: vi.fn(),
}));

vi.mock("@/client/sdk.gen", () => ({
    listTestCasesApiV1YvosWorkflowsWorkflowIdSimulatorCasesGet: sdk.list,
    createTestCaseApiV1YvosWorkflowsWorkflowIdSimulatorCasesPost: sdk.create,
    updateTestCaseApiV1YvosWorkflowsWorkflowIdSimulatorCasesCaseIdPut: sdk.update,
    deleteTestCaseApiV1YvosWorkflowsWorkflowIdSimulatorCasesCaseIdDelete: sdk.remove,
    nextLineApiV1YvosWorkflowsWorkflowIdSimulatorRunsRunIdNextLinePost: sdk.next,
    evaluateRunApiV1YvosWorkflowsWorkflowIdSimulatorRunsRunIdEvaluatePost: sdk.evaluate,
    createTextChatSessionApiV1WorkflowWorkflowIdTextChatSessionsPost: sdk.start,
    appendTextChatMessageApiV1WorkflowWorkflowIdTextChatSessionsRunIdMessagesPost: sdk.append,
    endTextChatSessionApiV1WorkflowWorkflowIdTextChatSessionsRunIdEndPost: sdk.end,
}));

import { AiSimulatorPanel } from "./AiSimulatorPanel";

const testCase = {
    id: 5, name: "Angry customer", persona: "You are Neha.", criteria: ["Says sorry"],
    max_turns: 3, last_result: null, last_run_at: null,
};
const session = (revision: number, is_completed = false) => ({
    data: {
        workflow_run_id: 77, workflow_id: 1, name: "SIM", state: "running", is_completed, revision,
        initial_context: {}, gathered_context: {}, annotations: {}, checkpoint: {},
        session_data: { version: 1, status: "idle", cursor_turn_id: null, turns: [], discarded_future: [], simulator: {} },
        created_at: "2026-12-25T00:00:00Z", updated_at: "2026-12-25T00:00:00Z",
    },
});
const verdict = {
    passed: true, summary: "Good call.", workflow_run_id: 77,
    results: [{ criterion: "Says sorry", passed: true, reason: "It said sorry." }],
};
const show = (props = {}) => render(
    <AiSimulatorPanel workflowId={1} ready disabled={false} disabledReason={null} {...props} />,
);

describe("AiSimulatorPanel", () => {
    beforeEach(() => {
        Object.values(sdk).forEach((fn) => fn.mockReset());
        sdk.list.mockResolvedValue({ data: [testCase] });
        sdk.start.mockResolvedValue(session(1));
        sdk.append.mockResolvedValue(session(2));
        sdk.end.mockResolvedValue(session(3, true));
        sdk.evaluate.mockResolvedValue({ data: verdict });
        Element.prototype.scrollTo = vi.fn() as never;
        Element.prototype.scrollIntoView = vi.fn();
    });

    it("plays the call until the caller hangs up, closes it and shows the result", async () => {
        sdk.next
            .mockResolvedValueOnce({ data: { text: "Where is my order?", ends_call: false } })
            .mockResolvedValueOnce({ data: { text: "Okay, bye.", ends_call: true } });
        show();
        fireEvent.click(await screen.findByRole("button", { name: "Run Angry customer" }));
        expect(await screen.findByText("It said sorry.")).toBeTruthy();
        expect(sdk.append.mock.calls.map(([call]) => call.body)).toEqual([
            { text: "Where is my order?", expected_revision: 1 },
            { text: "Okay, bye.", expected_revision: 2 },
        ]);
        expect(sdk.end).toHaveBeenCalledTimes(1);
        expect(sdk.evaluate.mock.calls[0][0].body).toEqual({ criteria: ["Says sorry"], test_case_id: 5 });
    });

    it("never goes past the turn limit", async () => {
        sdk.next.mockResolvedValue({ data: { text: "And another thing", ends_call: false } });
        show();
        fireEvent.click(await screen.findByRole("button", { name: "Run Angry customer" }));
        await screen.findByTestId("simulation-verdict");
        expect(sdk.append).toHaveBeenCalledTimes(3);
    });

    it("stops when asked, closes the chat and does not grade it", async () => {
        let answer: (value: unknown) => void = () => undefined;
        sdk.next.mockReturnValue(new Promise((resolve) => { answer = resolve; }));
        show();
        fireEvent.click(await screen.findByRole("button", { name: "Run Angry customer" }));
        await waitFor(() => expect(sdk.next).toHaveBeenCalled());
        fireEvent.click(screen.getByRole("button", { name: "Stop" }));
        answer({ data: { text: "Hello?", ends_call: false } });
        expect(await screen.findByText("Test stopped.")).toBeTruthy();
        expect(sdk.append).not.toHaveBeenCalled();
        expect(sdk.end).toHaveBeenCalledTimes(1);
        expect(sdk.evaluate).not.toHaveBeenCalled();
    });

    it("shows why a test broke and still closes the chat", async () => {
        sdk.next.mockResolvedValue({ error: { detail: "The model key was refused" } });
        show();
        fireEvent.click(await screen.findByRole("button", { name: "Run Angry customer" }));
        expect((await screen.findByRole("alert")).textContent).toContain("The model key was refused");
        expect(sdk.end).toHaveBeenCalledTimes(1);
    });

    it("saves a new test from an example with one check per line", async () => {
        sdk.list.mockResolvedValue({ data: [] });
        sdk.create.mockResolvedValue({ data: testCase });
        show();
        fireEvent.click(await screen.findByRole("button", { name: /Price shopper/ }));
        fireEvent.change(screen.getByLabelText(/must the agent do/i), { target: { value: " One \n\nTwo" } });
        fireEvent.click(screen.getByRole("button", { name: "Save test" }));
        await waitFor(() => expect(sdk.create).toHaveBeenCalled());
        expect(sdk.create.mock.calls[0][0].body).toMatchObject({ name: "Price shopper", criteria: ["One", "Two"] });
    });

    it("does not run while the tester is blocked or setup is refused", async () => {
        const { unmount } = show({ disabled: true, disabledReason: "Save first" });
        expect((await screen.findByRole("button", { name: "Run Angry customer" }) as HTMLButtonElement).disabled).toBe(true);
        unmount();
        show({ beforeStart: async () => false });
        fireEvent.click(await screen.findByRole("button", { name: "Run Angry customer" }));
        await Promise.resolve();
        expect(sdk.start).not.toHaveBeenCalled();
    });
});

// YourVoiceOS (fork, add-only): runs one simulated test call in text.
//
// The agent answers through its normal text chat; the caller's lines come from
// the simulator endpoints. Kept free of React so it can be tested on its own.

import {
    appendTextChatMessageApiV1WorkflowWorkflowIdTextChatSessionsRunIdMessagesPost,
    createTextChatSessionApiV1WorkflowWorkflowIdTextChatSessionsPost,
    endTextChatSessionApiV1WorkflowWorkflowIdTextChatSessionsRunIdEndPost,
    evaluateRunApiV1YvosWorkflowsWorkflowIdSimulatorRunsRunIdEvaluatePost,
    nextLineApiV1YvosWorkflowsWorkflowIdSimulatorRunsRunIdNextLinePost,
} from "@/client/sdk.gen";
import type { SimulationVerdict, TestCaseOut } from "@/client/types.gen";

import { type TextChatSession, toTextChatSession } from "./types";
import { extractSdkErrorMessage } from "./utils";

export type SimulationPhase = "connecting" | "caller" | "agent" | "checking";

export interface SimulationOutcome {
    status: "done" | "stopped";
    verdict: SimulationVerdict | null;
}

interface RunSimulationOptions {
    workflowId: number;
    testCase: TestCaseOut;
    initialContext: Record<string, string>;
    signal: AbortSignal;
    onPhase: (phase: SimulationPhase, callerLine?: string) => void;
    onSession: (session: TextChatSession) => void;
}

function unwrap<T>(response: { data?: T; error?: unknown }, fallback: string): T {
    if (response.error || !response.data) {
        throw new Error(extractSdkErrorMessage(response.error, fallback));
    }
    return response.data;
}

export async function runSimulation({
    workflowId,
    testCase,
    initialContext,
    signal,
    onPhase,
    onSession,
}: RunSimulationOptions): Promise<SimulationOutcome> {
    let session: TextChatSession | null = null;
    const update = (next: TextChatSession) => {
        session = next;
        onSession(next);
        return next;
    };
    // The chat is always closed, also after an error or Stop, so no test is
    // left open on the server.
    const close = async () => {
        if (!session || session.is_completed) return;
        const ended = await endTextChatSessionApiV1WorkflowWorkflowIdTextChatSessionsRunIdEndPost({
            path: { workflow_id: workflowId, run_id: session.workflow_run_id },
            body: {},
        });
        if (ended.data) update(toTextChatSession(ended.data));
    };

    let current: TextChatSession;
    try {
        onPhase("connecting");
        current = update(toTextChatSession(unwrap(
            await createTextChatSessionApiV1WorkflowWorkflowIdTextChatSessionsPost({
                path: { workflow_id: workflowId },
                body: {
                    name: `SIM-${testCase.name}`.slice(0, 80),
                    initial_context: initialContext,
                    annotations: {
                        tester: { source: "workflow_editor", modality: "text", ui_mode: "simulated" },
                        test_case_id: testCase.id,
                    },
                },
            }),
            "Could not start the test chat",
        )));

        for (let turn = 0; turn < testCase.max_turns; turn += 1) {
            if (signal.aborted || current.is_completed) break;
            onPhase("caller");
            const line = unwrap(
                await nextLineApiV1YvosWorkflowsWorkflowIdSimulatorRunsRunIdNextLinePost({
                    path: { workflow_id: workflowId, run_id: current.workflow_run_id },
                    body: { persona: testCase.persona },
                }),
                "The simulated caller did not answer",
            );
            if (signal.aborted || !line.text) break;
            onPhase("agent", line.text);
            current = update(toTextChatSession(unwrap(
                await appendTextChatMessageApiV1WorkflowWorkflowIdTextChatSessionsRunIdMessagesPost({
                    path: { workflow_id: workflowId, run_id: current.workflow_run_id },
                    body: { text: line.text, expected_revision: current.revision },
                }),
                "The agent did not answer",
            )));
            if (line.ends_call) break;
        }
    } catch (error) {
        await close().catch(() => undefined);
        throw error;
    }

    await close().catch(() => undefined);
    if (signal.aborted) return { status: "stopped", verdict: null };
    if (testCase.criteria.length === 0) return { status: "done", verdict: null };

    onPhase("checking");
    const verdict = unwrap(
        await evaluateRunApiV1YvosWorkflowsWorkflowIdSimulatorRunsRunIdEvaluatePost({
            path: { workflow_id: workflowId, run_id: current.workflow_run_id },
            body: { criteria: testCase.criteria, test_case_id: testCase.id },
        }),
        "The result could not be checked",
    );
    return { status: "done", verdict };
}

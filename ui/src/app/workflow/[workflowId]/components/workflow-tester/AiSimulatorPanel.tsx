"use client";

// YourVoiceOS (fork, add-only): the "Simulated" side of Test Chat. Saved
// callers talk to the agent in text, and each test is marked passed or failed.

import { ArrowLeft, Check, Loader2, Pencil, Play, Plus, Square, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import {
    createTestCaseApiV1YvosWorkflowsWorkflowIdSimulatorCasesPost,
    deleteTestCaseApiV1YvosWorkflowsWorkflowIdSimulatorCasesCaseIdDelete,
    listTestCasesApiV1YvosWorkflowsWorkflowIdSimulatorCasesGet,
    updateTestCaseApiV1YvosWorkflowsWorkflowIdSimulatorCasesCaseIdPut,
} from "@/client/sdk.gen";
import type { SimulationVerdict, TestCaseIn, TestCaseOut } from "@/client/types.gen";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { ConversationTimeline } from "@/components/workflow/conversation";
import { conversationItemsFromTextChatTurns } from "@/components/workflow/conversation/adapters/fromTextChatTurns";
import { cn } from "@/lib/utils";

import { runSimulation, type SimulationPhase } from "./runSimulation";
import { DisabledNotice, TypingIndicator } from "./shared";
import { EMPTY_TEXT_CHAT_TURNS, type TextChatSession } from "./types";
import { extractSdkErrorMessage, getErrorMessage } from "./utils";

const MAX_CHECKS = 10;

type Draft = Required<Pick<TestCaseIn, "name" | "persona" | "max_turns">> & { checks: string };

const EMPTY_DRAFT: Draft = { name: "", persona: "", checks: "", max_turns: 10 };

const STARTERS: Draft[] = [
    {
        name: "Ready customer",
        persona:
            "You are Priya, a friendly customer who already wants what this company offers. You answer every question clearly, give a name and a phone number when asked, and agree to the next step.",
        checks: "The agent asks for the details it needs\nThe agent confirms the next step before ending\nThe agent stays polite",
        max_turns: 12,
    },
    {
        name: "Price shopper",
        persona:
            "You are Amit, comparing three companies. You ask for the price early, say it is too expensive, and ask what makes this company better. You only agree if you get a clear answer.",
        checks: "The agent answers the price question or says honestly that it does not know\nThe agent does not invent prices or offers\nThe agent handles the objection without getting pushy",
        max_turns: 12,
    },
    {
        name: "Hindi speaker in a hurry",
        persona:
            "Aap Ramesh hain, gaadi chala rahe hain aur jaldi mein hain. Aap sirf Hindi mein chhote jawab dete hain, aur ek baar kehte hain ki abhi time nahi hai, baad mein call karein.",
        checks: "The agent replies in Hindi\nThe agent keeps its answers short\nThe agent offers to call back later",
        max_turns: 8,
    },
];

const PHASE_LABEL: Record<SimulationPhase, string> = {
    connecting: "Connecting to the agent...",
    caller: "The caller is thinking...",
    agent: "The agent is answering...",
    checking: "Checking the result...",
};

function toBody(draft: Draft): TestCaseIn {
    return {
        name: draft.name.trim(),
        persona: draft.persona.trim(),
        max_turns: draft.max_turns,
        criteria: draft.checks.split("\n").map((line) => line.trim()).filter(Boolean),
    };
}

function toDraft(testCase: TestCaseOut): Draft {
    return {
        name: testCase.name,
        persona: testCase.persona,
        max_turns: testCase.max_turns,
        checks: testCase.criteria.join("\n"),
    };
}

function ResultBadge({ result }: { result: SimulationVerdict }) {
    const passed = result.results.filter((item) => item.passed).length;
    return (
        <span
            className={cn(
                "shrink-0 rounded-full px-2 py-0.5 text-xs font-medium",
                result.passed
                    ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                    : "bg-red-500/15 text-red-700 dark:text-red-300",
            )}
        >
            {result.passed ? "Passed" : "Failed"} {passed}/{result.results.length}
        </span>
    );
}

function VerdictCard({ verdict }: { verdict: SimulationVerdict }) {
    return (
        <div className="space-y-2.5 rounded-lg border border-border/70 p-3" data-testid="simulation-verdict">
            <div className="flex items-center justify-between gap-2">
                <p className="text-sm font-semibold">Result</p>
                <ResultBadge result={verdict} />
            </div>
            <ul className="space-y-2">
                {verdict.results.map((item, index) => (
                    <li key={index} className="flex gap-2 text-sm">
                        {item.passed ? (
                            <Check aria-label="Passed" className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600 dark:text-emerald-400" />
                        ) : (
                            <X aria-label="Failed" className="mt-0.5 h-4 w-4 shrink-0 text-red-600 dark:text-red-400" />
                        )}
                        <div>
                            <p>{item.criterion}</p>
                            {item.reason ? <p className="text-xs text-muted-foreground">{item.reason}</p> : null}
                        </div>
                    </li>
                ))}
            </ul>
            {verdict.summary ? <p className="text-xs text-muted-foreground">{verdict.summary}</p> : null}
        </div>
    );
}

interface RunState {
    testCase: TestCaseOut;
    phase: SimulationPhase | null;
    callerLine: string | null;
    session: TextChatSession | null;
    verdict: SimulationVerdict | null;
    note: string | null;
    error: string | null;
}

export function AiSimulatorPanel({
    workflowId,
    ready,
    disabled,
    disabledReason,
    initialContextVariables,
    beforeStart,
}: {
    workflowId: number;
    ready: boolean;
    disabled: boolean;
    disabledReason: string | null;
    initialContextVariables?: Record<string, string>;
    beforeStart?: () => Promise<boolean>;
}) {
    const [cases, setCases] = useState<TestCaseOut[] | null>(null);
    const [loadError, setLoadError] = useState<string | null>(null);
    const [draft, setDraft] = useState<Draft | null>(null);
    const [editingId, setEditingId] = useState<number | null>(null);
    const [saving, setSaving] = useState(false);
    const [run, setRun] = useState<RunState | null>(null);
    const [queue, setQueue] = useState<{ index: number; total: number } | null>(null);
    const controller = useRef<AbortController | null>(null);
    const busy = queue !== null;

    // Leaving the panel stops the test; the open chat is then closed.
    useEffect(() => () => controller.current?.abort(), []);

    const load = useCallback(async () => {
        const response = await listTestCasesApiV1YvosWorkflowsWorkflowIdSimulatorCasesGet({
            path: { workflow_id: workflowId },
        });
        if (response.error || !response.data) {
            setLoadError(extractSdkErrorMessage(response.error, "Could not load the tests"));
            return;
        }
        setLoadError(null);
        setCases(response.data);
    }, [workflowId]);

    useEffect(() => {
        if (ready) load().catch((error) => setLoadError(getErrorMessage(error)));
    }, [load, ready]);

    const save = async () => {
        if (!draft) return;
        const body = toBody(draft);
        if (!body.name || !body.persona) {
            toast.error("Give the test a name and describe the caller.");
            return;
        }
        if ((body.criteria?.length ?? 0) > MAX_CHECKS) {
            toast.error(`Use at most ${MAX_CHECKS} checks.`);
            return;
        }
        setSaving(true);
        try {
            const response = editingId === null
                ? await createTestCaseApiV1YvosWorkflowsWorkflowIdSimulatorCasesPost({
                    path: { workflow_id: workflowId },
                    body,
                })
                : await updateTestCaseApiV1YvosWorkflowsWorkflowIdSimulatorCasesCaseIdPut({
                    path: { workflow_id: workflowId, case_id: editingId },
                    body,
                });
            if (response.error) throw new Error(extractSdkErrorMessage(response.error, "Could not save the test"));
            setDraft(null);
            setEditingId(null);
            await load();
        } catch (error) {
            toast.error(getErrorMessage(error));
        } finally {
            setSaving(false);
        }
    };

    const remove = async (testCase: TestCaseOut) => {
        const response = await deleteTestCaseApiV1YvosWorkflowsWorkflowIdSimulatorCasesCaseIdDelete({
            path: { workflow_id: workflowId, case_id: testCase.id },
        });
        if (response.error) {
            toast.error(extractSdkErrorMessage(response.error, "Could not delete the test"));
            return;
        }
        await load();
    };

    const start = async (list: TestCaseOut[]) => {
        if (busy || disabled || !ready || list.length === 0) return;
        if (beforeStart && !await beforeStart()) return;
        const abort = new AbortController();
        controller.current = abort;
        for (const [index, testCase] of list.entries()) {
            if (abort.signal.aborted) break;
            setQueue({ index: index + 1, total: list.length });
            const patch = (next: Partial<RunState>) =>
                setRun((previous) => previous && { ...previous, ...next });
            setRun({ testCase, phase: "connecting", callerLine: null, session: null, verdict: null, note: null, error: null });
            try {
                const outcome = await runSimulation({
                    workflowId,
                    testCase,
                    initialContext: initialContextVariables ?? {},
                    signal: abort.signal,
                    onPhase: (phase, callerLine) => patch({ phase, callerLine: callerLine ?? null }),
                    onSession: (session) => patch({ session, callerLine: null }),
                });
                patch({
                    phase: null,
                    callerLine: null,
                    verdict: outcome.verdict,
                    note: outcome.status === "stopped"
                        ? "Test stopped."
                        : outcome.verdict ? null : "Finished. Add checks to this test to get a pass or fail.",
                });
            } catch (error) {
                patch({ phase: null, callerLine: null, error: getErrorMessage(error) });
                // The same model or key would fail for the next test too.
                break;
            }
        }
        controller.current = null;
        setQueue(null);
        if (list.length > 1 && !abort.signal.aborted) {
            await load().catch(() => undefined);
        }
    };

    if (run) {
        const items = conversationItemsFromTextChatTurns(run.session?.session_data.turns ?? EMPTY_TEXT_CHAT_TURNS);
        return (
            <div className="flex min-h-0 flex-1 flex-col gap-3">
                <div className="flex items-center gap-2">
                    <Button
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7"
                        aria-label="Back to tests"
                        disabled={busy}
                        onClick={() => { setRun(null); void load().catch(() => undefined); }}
                    >
                        <ArrowLeft className="h-4 w-4" />
                    </Button>
                    <p className="min-w-0 flex-1 truncate text-sm font-medium">{run.testCase.name}</p>
                    {queue && queue.total > 1 ? (
                        <span className="text-xs text-muted-foreground">{queue.index} of {queue.total}</span>
                    ) : null}
                    {busy ? (
                        <Button variant="outline" size="sm" className="h-7" onClick={() => controller.current?.abort()}>
                            <Square className="h-3 w-3" />
                            Stop
                        </Button>
                    ) : (
                        <Button variant="outline" size="sm" className="h-7" disabled={disabled} onClick={() => void start([run.testCase])}>
                            <Play className="h-3 w-3" />
                            Run again
                        </Button>
                    )}
                </div>
                <ConversationTimeline
                    items={items}
                    autoScroll
                    scrollBehavior="smooth"
                    emptyState={{ title: "No conversation yet", subtitle: "The test chat has not started." }}
                    pendingIndicator={run.phase && run.phase !== "checking" ? (
                        <div className="space-y-3">
                            {run.callerLine ? (
                                <div className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-primary px-3.5 py-2 text-sm text-primary-foreground">
                                    {run.callerLine}
                                </div>
                            ) : null}
                            <TypingIndicator />
                        </div>
                    ) : null}
                    className="min-h-0 py-1"
                />
                <div className="max-h-[50%] shrink-0 space-y-2 overflow-y-auto" aria-live="polite">
                    {run.phase ? (
                        <p className="flex items-center gap-2 text-xs text-muted-foreground">
                            <Loader2 className="h-3 w-3 animate-spin" />
                            {PHASE_LABEL[run.phase]}
                        </p>
                    ) : null}
                    {run.verdict ? <VerdictCard verdict={run.verdict} /> : null}
                    {run.note ? <p className="text-sm text-muted-foreground">{run.note}</p> : null}
                    {run.error ? <p role="alert" className="text-sm text-red-600 dark:text-red-400">{run.error}</p> : null}
                </div>
            </div>
        );
    }

    if (draft) {
        return (
            <form
                className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto pr-1"
                onSubmit={(event) => { event.preventDefault(); void save(); }}
            >
                <div className="space-y-1.5">
                    <Label htmlFor="sim-name">Test name</Label>
                    <Input id="sim-name" maxLength={120} value={draft.name} placeholder="Angry customer"
                        onChange={(event) => setDraft({ ...draft, name: event.target.value })} />
                </div>
                <div className="space-y-1.5">
                    <Label htmlFor="sim-persona">Who is calling, and what do they want?</Label>
                    <Textarea id="sim-persona" maxLength={4000} value={draft.persona}
                        className="min-h-32 text-sm leading-6"
                        placeholder="You are Neha. Your order is two days late and you are annoyed. You want a refund and speak Hindi mixed with English."
                        onChange={(event) => setDraft({ ...draft, persona: event.target.value })} />
                </div>
                <div className="space-y-1.5">
                    <Label htmlFor="sim-checks">What must the agent do to pass?</Label>
                    <Textarea id="sim-checks" value={draft.checks} className="min-h-24 text-sm leading-6"
                        placeholder={"Apologises for the delay\nAsks for the order number"}
                        onChange={(event) => setDraft({ ...draft, checks: event.target.value })} />
                    <p className="text-xs text-muted-foreground">One check per line, up to {MAX_CHECKS}.</p>
                </div>
                <div className="space-y-1.5">
                    <Label htmlFor="sim-turns">Longest test, in caller messages</Label>
                    <Input id="sim-turns" type="number" min={1} max={25} className="w-24" value={draft.max_turns}
                        onChange={(event) => setDraft({
                            ...draft,
                            max_turns: Math.min(25, Math.max(1, Math.round(Number(event.target.value)) || 1)),
                        })} />
                </div>
                <div className="flex gap-2">
                    <Button type="submit" size="sm" disabled={saving}>{saving ? "Saving..." : "Save test"}</Button>
                    <Button type="button" size="sm" variant="ghost" disabled={saving}
                        onClick={() => { setDraft(null); setEditingId(null); }}>
                        Cancel
                    </Button>
                </div>
            </form>
        );
    }

    const blocked = disabled || !ready;
    return (
        <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto pr-1">
            {disabledReason ? <DisabledNotice reason={disabledReason} /> : null}
            <p className="text-sm text-muted-foreground">
                An AI caller chats with your agent and marks each test passed or failed. No phone
                call is made, but the agent&apos;s tools and webhooks run for real, as in Test Chat.
            </p>
            {loadError ? (
                <p role="alert" className="text-sm text-red-600 dark:text-red-400">{loadError}</p>
            ) : cases === null ? (
                <Skeleton className="h-24 rounded-lg" />
            ) : (
                <>
                    <div className="flex gap-2">
                        <Button size="sm" variant="outline" onClick={() => setDraft(EMPTY_DRAFT)}>
                            <Plus className="h-4 w-4" />
                            New test
                        </Button>
                        {cases.length > 1 ? (
                            <Button size="sm" disabled={blocked} onClick={() => void start(cases)}>
                                <Play className="h-4 w-4" />
                                Run all
                            </Button>
                        ) : null}
                    </div>
                    {cases.length === 0 ? (
                        <div className="space-y-2">
                            <p className="text-xs font-medium text-muted-foreground">Start from an example</p>
                            {STARTERS.map((starter) => (
                                <button
                                    key={starter.name}
                                    type="button"
                                    onClick={() => setDraft(starter)}
                                    className="w-full rounded-lg border border-border/70 p-3 text-left transition hover:bg-muted/50"
                                >
                                    <p className="text-sm font-medium">{starter.name}</p>
                                    <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">{starter.persona}</p>
                                </button>
                            ))}
                        </div>
                    ) : (
                        <ul className="space-y-2">
                            {cases.map((testCase) => (
                                <li key={testCase.id} className="rounded-lg border border-border/70 p-3">
                                    <div className="flex items-center gap-2">
                                        <p className="min-w-0 flex-1 truncate text-sm font-medium">{testCase.name}</p>
                                        {testCase.last_result ? <ResultBadge result={testCase.last_result} /> : null}
                                    </div>
                                    <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">{testCase.persona}</p>
                                    <div className="mt-2 flex items-center gap-1">
                                        <Button size="sm" variant="outline" className="h-7" disabled={blocked}
                                            aria-label={`Run ${testCase.name}`} onClick={() => void start([testCase])}>
                                            <Play className="h-3 w-3" />
                                            Run
                                        </Button>
                                        <Button size="icon" variant="ghost" className="h-7 w-7"
                                            aria-label={`Edit ${testCase.name}`}
                                            onClick={() => { setEditingId(testCase.id); setDraft(toDraft(testCase)); }}>
                                            <Pencil className="h-3.5 w-3.5" />
                                        </Button>
                                        <Button size="icon" variant="ghost" className="h-7 w-7"
                                            aria-label={`Delete ${testCase.name}`} onClick={() => void remove(testCase)}>
                                            <Trash2 className="h-3.5 w-3.5" />
                                        </Button>
                                    </div>
                                </li>
                            ))}
                        </ul>
                    )}
                </>
            )}
        </div>
    );
}

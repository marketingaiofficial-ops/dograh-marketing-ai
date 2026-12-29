import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { useModelSetup } from "@/components/onboarding/useModelSetup";
import { BuilderDograhGate } from "@/components/workflow-builder/BuilderDograhGate";

import { ModelAccountOfferProvider, useOffersModelAccount } from "./ModelAccountOffer";

const mocks = vi.hoisted(() => ({ me: vi.fn(), current: vi.fn(), proceed: vi.fn(), stopped: vi.fn(), org: "1", status: "missing" }));

vi.mock("@/client/sdk.gen", () => ({
    getAuthUserApiV1UserAuthUserGet: mocks.me,
    getDefaultModelConfiguration: mocks.current,
}));
vi.mock("@/lib/auth", () => ({ useAuth: () => ({ user: { id: "7", organizationId: mocks.org }, loading: false }) }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("posthog-js", () => ({ default: { capture: vi.fn() } }));
vi.mock("@/context/AppConfigContext", () => ({ useAppConfig: () => ({ config: { deploymentMode: "oss" } }) }));
vi.mock("@/context/DograhAccountContext", () => ({ useDograhAccount: () => ({ status: mocks.status, refresh: vi.fn() }) }));
vi.mock("@/context/OnboardingContext", () => ({ useOnboarding: () => ({ loading: false, hasCompletedAction: () => false, markActionCompleted: vi.fn() }) }));
vi.mock("@/components/yvos/BrandingContext", () => ({ useBrandName: () => "YourVoiceOS" }));
vi.mock("@/components/workflow/useCreateBlankWorkflow", () => ({ useCreateBlankWorkflow: () => ({ createBlankWorkflow: vi.fn(), pendingLabel: null, ready: true }) }));
vi.mock("@/components/model-connections/DograhAccountConnect", () => ({ DograhAccountConnectFlow: () => <p>connect form</p> }));

const as = (isAdmin: boolean) => mocks.me.mockResolvedValue({ data: { is_superuser: isAdmin } });
const wrap = (node: ReactNode) => render(<ModelAccountOfferProvider>{node}</ModelAccountOfferProvider>);

function Offer() {
    return <p>{useOffersModelAccount() ? "offered" : "hidden"}</p>;
}

function Call() {
    const { ensureSetup, setupModal } = useModelSetup("call");
    return <>
        <button onClick={async () => { if (await ensureSetup()) mocks.proceed(); else mocks.stopped(); }}>Call</button>
        {setupModal}
    </>;
}

describe("models account offer", () => {
    beforeEach(() => {
        vi.clearAllMocks();
        mocks.org = "1";
        mocks.status = "missing";
    });

    it("is for platform admins only, and hidden when that can't be read", async () => {
        as(true);
        const admin = wrap(<Offer />);
        expect(screen.getByText("hidden")).toBeTruthy();
        expect(await screen.findByText("offered")).toBeTruthy();
        admin.unmount();
        mocks.me.mockRejectedValue(new Error("offline"));
        wrap(<Offer />);
        await waitFor(() => expect(mocks.me).toHaveBeenCalledTimes(2));
        expect(screen.getByText("hidden")).toBeTruthy();
    });

    it("does not stop a customer's call when their models are already set up", async () => {
        as(false);
        mocks.current.mockResolvedValue({ data: { model_configuration_uuid: "abc" } });
        wrap(<Call />);
        fireEvent.click(screen.getByText("Call"));
        await waitFor(() => expect(mocks.proceed).toHaveBeenCalledOnce());
        expect(screen.queryByRole("dialog")).toBeNull();
    });

    it("asks a customer without models only for their own keys", async () => {
        as(false);
        mocks.current.mockResolvedValue({ data: { model_configuration_uuid: null } });
        wrap(<Call />);
        fireEvent.click(screen.getByText("Call"));
        expect(await screen.findByText("Your own provider keys")).toBeTruthy();
        expect(screen.queryByText("connect form")).toBeNull();
        expect(screen.queryByText(/credits/)).toBeNull();
        fireEvent.click(screen.getByText("Skip for now"));
        await waitFor(() => expect(mocks.proceed).toHaveBeenCalledOnce());
    });

    it("starts one call for a double click and none after the page is left", async () => {
        as(false);
        let answer: (value: unknown) => void = () => undefined;
        mocks.current.mockImplementation(() => new Promise((done) => { answer = done; }));
        const page = wrap(<Call />);
        fireEvent.click(screen.getByText("Call"));
        fireEvent.click(screen.getByText("Call"));
        await waitFor(() => expect(mocks.stopped).toHaveBeenCalledOnce());
        answer({ data: { model_configuration_uuid: "abc" } });
        await waitFor(() => expect(mocks.proceed).toHaveBeenCalledOnce());
        fireEvent.click(screen.getByText("Call"));
        page.unmount();
        answer({ data: { model_configuration_uuid: "abc" } });
        await waitFor(() => expect(mocks.stopped).toHaveBeenCalledTimes(2));
        expect(mocks.proceed).toHaveBeenCalledOnce();
    });

    it("tells a customer the AI builder is off, but still helps one whose key broke", async () => {
        as(false);
        const missing = wrap(<BuilderDograhGate reason="missing" onConnected={vi.fn()} offerBlankCanvas />);
        expect(screen.getByText("The AI builder is not available in this workspace")).toBeTruthy();
        expect(screen.queryByText("connect form")).toBeNull();
        missing.unmount();
        wrap(<BuilderDograhGate reason="invalid" onConnected={vi.fn()} offerBlankCanvas />);
        expect(screen.getByText("connect form")).toBeTruthy();
    });
});

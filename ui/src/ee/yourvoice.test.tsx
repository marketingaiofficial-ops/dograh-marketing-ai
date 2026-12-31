import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { auth, sdk, toast } = vi.hoisted(() => ({
    auth: {
        user: null as null | { id: number; email: string },
        loading: false,
        logout: vi.fn(),
    },
    sdk: {
        listInvitationsApiV1TeamInvitationsGet: vi.fn(),
        createInvitationApiV1TeamInvitationsPost: vi.fn(),
        revokeInvitationApiV1TeamInvitationsInvitationIdDelete: vi.fn(),
        changeMemberRoleApiV1TeamMembersUserIdPatch: vi.fn(),
        lookupInvitationApiV1TeamInvitationsLookupGet: vi.fn(),
        acceptInvitationApiV1TeamInvitationsAcceptPost: vi.fn(),
        signupWithInvitationApiV1TeamInvitationsSignupPost: vi.fn(),
        loginApiV1AuthLoginPost: vi.fn(),
        invitationDeliveryApiV1TeamInvitationsDeliveryGet: vi.fn(),
        createWorkspaceApiV1TeamWorkspacesPost: vi.fn(),
    },
    toast: { success: vi.fn(), error: vi.fn() },
}));

vi.mock("@/lib/auth", () => ({ useAuth: () => auth }));
vi.mock("@/client/sdk.gen", () => sdk);
vi.mock("sonner", () => ({ toast }));
const { restartApp } = vi.hoisted(() => ({ restartApp: vi.fn() }));
vi.mock("@/lib/browserReload", () => ({ restartApp }));
vi.mock("@/context/AccessContext", () => ({
    useAccess: () => ({ access: { deployment_mode: "oss", manages_membership: true, auth_provider: "local" } }),
}));

import {
    AcceptInvitation,
    canAddWorkspace,
    changeMemberRole,
    CreateWorkspaceDialog,
    EnterpriseNotice,
    InvitationsSection,
    LicenseSection,
    RolesSection,
    teamFeaturesEnabled,
} from "@/ee";

const roles = [
    { role: "owner", description: "Everything", permissions: [], assignable: true },
    { role: "admin", description: "Manages members", permissions: [], assignable: true },
    { role: "editor", description: "Builds agents", permissions: [], assignable: true },
    { role: "viewer", description: "Read only", permissions: [], assignable: true },
];

const lookup = {
    workspace_name: "Acme",
    email: "new@example.com",
    role: "editor",
    invited_by_email: "owner@example.com",
    account_exists: false,
};

let assigned: string;
beforeEach(() => {
    vi.clearAllMocks();
    auth.user = null;
    auth.loading = false;
    sdk.listInvitationsApiV1TeamInvitationsGet.mockResolvedValue({ data: { invitations: [] } });
    sdk.lookupInvitationApiV1TeamInvitationsLookupGet.mockResolvedValue({ data: lookup });
    sdk.invitationDeliveryApiV1TeamInvitationsDeliveryGet.mockResolvedValue({ data: { delivery: "link" } });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue({ ok: true }));
    assigned = "";
    Object.defineProperty(window, "location", {
        configurable: true,
        value: { origin: "http://localhost:3010", reload: vi.fn(), set href(v: string) { assigned = v; }, get href() { return assigned; } },
    });
});

describe("Enterprise upsell", () => {
    it("is hidden", () => {
        const { container } = render(<><EnterpriseNotice>Upgrade to Dograh Enterprise</EnterpriseNotice><LicenseSection /></>);
        expect(container.textContent).toBe("");
    });

    it("team features need Dograh-managed local sign-in", () => {
        expect(teamFeaturesEnabled({ manages_membership: true, auth_provider: "local" } as never)).toBe(true);
        expect(teamFeaturesEnabled({ manages_membership: false, auth_provider: "stack" } as never)).toBe(false);
        expect(teamFeaturesEnabled(null)).toBe(false);
    });
});

describe("InvitationsSection", () => {
    it("creates a link, shows it, lists and cancels pending invitations", async () => {
        const pending = { id: 7, email: "new@example.com", role: "editor", created_at: "2026-12-16", expires_at: "2026-12-23" };
        sdk.createInvitationApiV1TeamInvitationsPost.mockResolvedValue({ data: { ...pending, token: "tok123", delivery: "link" } });
        sdk.revokeInvitationApiV1TeamInvitationsInvitationIdDelete.mockResolvedValue({ data: undefined });
        render(<InvitationsSection roles={roles} />);
        expect(await screen.findByText("No pending invitations.")).toBeTruthy();

        sdk.listInvitationsApiV1TeamInvitationsGet.mockResolvedValue({ data: { invitations: [pending] } });
        fireEvent.change(screen.getByLabelText("Email"), { target: { value: "new@example.com" } });
        fireEvent.click(screen.getByRole("button", { name: "Send invitation" }));

        await waitFor(() => expect(sdk.createInvitationApiV1TeamInvitationsPost).toHaveBeenCalledWith({
            body: { email: "new@example.com", role: "viewer" },
        }));
        expect(((await screen.findByLabelText("Invitation link")) as HTMLInputElement).value)
            .toBe("http://localhost:3010/invite/tok123");
        expect(await screen.findByRole("button", { name: "Cancel invitation for new@example.com" })).toBeTruthy();

        fireEvent.click(screen.getByRole("button", { name: "Cancel invitation for new@example.com" }));
        await waitFor(() => expect(sdk.revokeInvitationApiV1TeamInvitationsInvitationIdDelete)
            .toHaveBeenCalledWith({ path: { invitation_id: 7 } }));
    });

    it("reports a refused invitation", async () => {
        sdk.createInvitationApiV1TeamInvitationsPost.mockResolvedValue({ error: { detail: "x is already a member" } });
        render(<InvitationsSection roles={roles} />);
        fireEvent.change(screen.getByLabelText("Email"), { target: { value: "x@example.com" } });
        fireEvent.click(screen.getByRole("button", { name: "Send invitation" }));
        await waitFor(() => expect(toast.error).toHaveBeenCalledWith("x is already a member"));
        expect(screen.queryByLabelText("Invitation link")).toBeNull();
    });
});

it("shows three roles, named like Retell's", () => {
    render(<RolesSection />);
    const rows = screen.getAllByRole("row").slice(1);
    expect(rows.map((r) => r.querySelector("td")?.textContent)).toEqual(["Admin", "Developer", "Member"]);
});

it("invites as Member by default", async () => {
    render(<InvitationsSection roles={roles} />);
    expect((await screen.findByLabelText("Role for the invited member")).textContent).toBe("Member");
});

it("changeMemberRole calls the YourVoiceOS route", async () => {
    sdk.changeMemberRoleApiV1TeamMembersUserIdPatch.mockResolvedValue({ data: {} });
    await changeMemberRole(5, "viewer");
    expect(sdk.changeMemberRoleApiV1TeamMembersUserIdPatch).toHaveBeenCalledWith({ path: { user_id: 5 }, body: { role: "viewer" } });
});

describe("AcceptInvitation", () => {
    it("lets a new person create an account and join", async () => {
        sdk.signupWithInvitationApiV1TeamInvitationsSignupPost.mockResolvedValue({ data: { token: "jwt", user: { id: 9 } } });
        render(<AcceptInvitation token="tok" />);
        expect(await screen.findByRole("heading", { name: "Create your account" })).toBeTruthy();
        expect((screen.getByLabelText("Email") as HTMLInputElement).value).toBe("new@example.com");
        fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Neha" } });
        fireEvent.change(screen.getByLabelText("Set a password"), { target: { value: "password123" } });
        fireEvent.change(screen.getByLabelText("Confirm password"), { target: { value: "password123" } });
        fireEvent.click(screen.getByRole("button", { name: "Create account and join" }));
        await waitFor(() => expect(assigned).toBe("/after-sign-in"));
        expect(sdk.signupWithInvitationApiV1TeamInvitationsSignupPost).toHaveBeenCalledWith({
            body: { token: "tok", password: "password123", name: "Neha" },
        });
        expect(fetch).toHaveBeenCalledWith("/api/auth/session", expect.anything());
    });

    it("says where to sign in when the workspace has a panel of its own", async () => {
        vi.mocked(fetch).mockResolvedValueOnce(Response.json({ detail: "This account belongs to Acme. Sign in at https://app.acme.in" }, { status: 403 }));
        render(<AcceptInvitation token="tok" />);
        fireEvent.change(await screen.findByLabelText("Set a password"), { target: { value: "password123" } });
        fireEvent.change(screen.getByLabelText("Confirm password"), { target: { value: "password123" } });
        fireEvent.click(screen.getByRole("button", { name: "Create account and join" }));
        expect((await screen.findByRole("alert")).textContent).toMatch(/You joined .*https:\/\/app\.acme\.in/);
        expect(assigned).not.toBe("/after-sign-in");
    });

    it("needs the password twice and at least 8 characters before creating the account", async () => {
        render(<AcceptInvitation token="tok" />);
        fireEvent.change(await screen.findByLabelText("Set a password"), { target: { value: "short" } });
        fireEvent.change(screen.getByLabelText("Confirm password"), { target: { value: "short" } });
        fireEvent.submit(screen.getByRole("button", { name: "Create account and join" }).closest("form")!);
        expect((await screen.findByRole("alert")).textContent).toMatch(/at least 8 characters/);
        fireEvent.change(screen.getByLabelText("Set a password"), { target: { value: "password123" } });
        fireEvent.change(screen.getByLabelText("Confirm password"), { target: { value: "password124" } });
        fireEvent.click(screen.getByRole("button", { name: "Create account and join" }));
        expect((await screen.findByRole("alert")).textContent).toMatch(/don't match/);
        expect(sdk.signupWithInvitationApiV1TeamInvitationsSignupPost).not.toHaveBeenCalled();
        fireEvent.click(screen.getAllByRole("button", { name: "Show password" })[0]);
        expect((screen.getByLabelText("Set a password") as HTMLInputElement).type).toBe("text");
    });

    it("signs an existing account in, then accepts with its token", async () => {
        sdk.lookupInvitationApiV1TeamInvitationsLookupGet.mockResolvedValue({ data: { ...lookup, account_exists: true } });
        sdk.loginApiV1AuthLoginPost.mockResolvedValue({ data: { token: "jwt", user: { id: 9 } } });
        sdk.acceptInvitationApiV1TeamInvitationsAcceptPost.mockResolvedValue({ data: { id: 3, name: "Acme", role: "editor" } });
        render(<AcceptInvitation token="tok" />);
        expect(await screen.findByRole("heading", { name: "Sign in to join" })).toBeTruthy();
        expect(screen.getByRole("link", { name: "Forgot password?" }).getAttribute("href")).toBe("/auth/forgot-password");
        fireEvent.change(screen.getByLabelText("Password"), { target: { value: "pw" } });
        fireEvent.click(screen.getByRole("button", { name: "Sign in and join" }));
        await waitFor(() => expect(assigned).toBe("/after-sign-in"));
        expect(sdk.loginApiV1AuthLoginPost).toHaveBeenCalledWith({ body: { email: "new@example.com", password: "pw" } });
        expect(sdk.acceptInvitationApiV1TeamInvitationsAcceptPost).toHaveBeenCalledWith({
            body: { token: "tok" }, headers: { Authorization: "Bearer jwt" },
        });
    });

    it("accepts for the signed-in invitee and refuses another account", async () => {
        sdk.acceptInvitationApiV1TeamInvitationsAcceptPost.mockResolvedValue({ data: { id: 3, name: "Acme", role: "editor" } });
        auth.user = { id: 1, email: "other@example.com" };
        const { unmount } = render(<AcceptInvitation token="tok" />);
        expect(await screen.findByText(/You are signed in as other@example.com/)).toBeTruthy();
        expect(screen.queryByRole("button", { name: "Join Acme" })).toBeNull();
        unmount();

        auth.user = { id: 2, email: "New@Example.com" };
        render(<AcceptInvitation token="tok" />);
        fireEvent.click(await screen.findByRole("button", { name: "Join Acme" }));
        await waitFor(() => expect(assigned).toBe("/after-sign-in"));
        expect(sdk.acceptInvitationApiV1TeamInvitationsAcceptPost).toHaveBeenCalledWith({ body: { token: "tok" } });
    });

    it("explains an expired or used link", async () => {
        sdk.lookupInvitationApiV1TeamInvitationsLookupGet.mockResolvedValue({ error: { detail: "This invitation link is no longer valid. Ask for a new one." } });
        render(<AcceptInvitation token="old" />);
        expect((await screen.findByRole("alert")).textContent).toMatch(/no longer valid/);
    });
});

describe("Dograh-style Invitations card", () => {
    it("says it will email and hides the link when email is set up", async () => {
        sdk.invitationDeliveryApiV1TeamInvitationsDeliveryGet.mockResolvedValue({ data: { delivery: "email" } });
        sdk.createInvitationApiV1TeamInvitationsPost.mockResolvedValue({
            data: { id: 1, email: "c@example.com", role: "viewer", created_at: "", expires_at: "2026-12-23", delivery: "email", token: null },
        });
        render(<InvitationsSection roles={roles} />);
        expect(await screen.findByText(/We will email the invitation/)).toBeTruthy();
        expect(screen.getByRole("heading", { name: "Invitations" }) ?? screen.getByText("Invitations")).toBeTruthy();
        expect((screen.getByLabelText("Email") as HTMLInputElement).placeholder).toBe("colleague@example.com");
        fireEvent.change(screen.getByLabelText("Email"), { target: { value: "c@example.com" } });
        fireEvent.click(screen.getByRole("button", { name: "Send invitation" }));
        await waitFor(() => expect(toast.success).toHaveBeenCalledWith("Invitation sent to c@example.com"));
        expect(screen.queryByLabelText("Invitation link")).toBeNull();
    });
});

describe("CreateWorkspaceDialog", () => {
    it("creates a workspace and opens it", async () => {
        sdk.createWorkspaceApiV1TeamWorkspacesPost.mockResolvedValue({ data: { id: 5, name: "Client A", role: "owner" } });
        render(<CreateWorkspaceDialog open onOpenChange={() => {}} />);
        fireEvent.change(screen.getByLabelText("Workspace name"), { target: { value: " Client A " } });
        fireEvent.click(screen.getByRole("button", { name: "Create workspace" }));
        await waitFor(() => expect(restartApp).toHaveBeenCalled());
        expect(sdk.createWorkspaceApiV1TeamWorkspacesPost).toHaveBeenCalledWith({ body: { name: "Client A" } });
    });

    it("keeps the dialog open on an error", async () => {
        sdk.createWorkspaceApiV1TeamWorkspacesPost.mockResolvedValue({ error: { detail: "You can own up to 25 workspaces." } });
        render(<CreateWorkspaceDialog open onOpenChange={() => {}} />);
        fireEvent.change(screen.getByLabelText("Workspace name"), { target: { value: "X" } });
        fireEvent.click(screen.getByRole("button", { name: "Create workspace" }));
        await waitFor(() => expect(toast.error).toHaveBeenCalledWith("You can own up to 25 workspaces."));
        expect(restartApp).not.toHaveBeenCalled();
    });
});

describe("canAddWorkspace", () => {
    const base = { manages_membership: true, auth_provider: "local" } as const;
    it("lets only Admins (and people with no workspace) add workspaces", () => {
        const as = (role?: string) =>
            canAddWorkspace({ ...base, workspace: role ? { id: 1, name: "Acme", role } : null } as never);
        expect(as("owner")).toBe(true);
        expect(as("admin")).toBe(true);
        expect(as("editor")).toBe(false);
        expect(as("viewer")).toBe(false);
        expect(as()).toBe(true);
        expect(canAddWorkspace({ ...base, auth_provider: "stack", workspace: null } as never)).toBe(false);
    });
});

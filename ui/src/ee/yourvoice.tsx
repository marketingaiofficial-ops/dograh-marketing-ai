"use client";

// YourVoiceOS edition surfaces (add-only fork overlay).
//
// Dograh's Community surfaces (./community.tsx) point every team feature at a
// paid Dograh Enterprise licence. YourVoiceOS has its own team invitations and
// role changes (api/routes/team_invites.py, under /api/v1/team), so this file
// replaces those surfaces and hides the "Upgrade to Dograh Enterprise" notes.
// ./community.tsx is left untouched; ./index.ts picks which file is used.

import { Copy, Eye, EyeOff, Trash2 } from "lucide-react";
import { type FC, type ReactNode, useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import {
    acceptInvitationApiV1TeamInvitationsAcceptPost,
    changeMemberRoleApiV1TeamMembersUserIdPatch,
    createInvitationApiV1TeamInvitationsPost,
    createWorkspaceApiV1TeamWorkspacesPost,
    invitationDeliveryApiV1TeamInvitationsDeliveryGet,
    listInvitationsApiV1TeamInvitationsGet,
    loginApiV1AuthLoginPost,
    lookupInvitationApiV1TeamInvitationsLookupGet,
    revokeInvitationApiV1TeamInvitationsInvitationIdDelete,
    signupWithInvitationApiV1TeamInvitationsSignupPost,
} from "@/client/sdk.gen";
import type { AccessContextResponse, InvitationLookupResponse, InvitationResponse, RoleInfo } from "@/client/types.gen";
import { PageSection } from "@/components/layout/PageLayout";
import SpinLoader from "@/components/SpinLoader";
import { Button } from "@/components/ui/button";
import {
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
} from "@/components/ui/select";
import {
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from "@/components/ui/table";
import { useAccess } from "@/context/AccessContext";
import { roleLabel } from "@/lib/access/permissions";
import { detailFromError } from "@/lib/apiError";
import { useAuth } from "@/lib/auth";
import { startSession } from "@/lib/auth/startSession";
import { restartApp } from "@/lib/browserReload";

/** Create another workspace (an agency keeps one per client), then open it. */
export function CreateWorkspaceDialog({ open, onOpenChange }: {
    open: boolean;
    onOpenChange: (open: boolean) => void;
}) {
    const [name, setName] = useState("");
    const [saving, setSaving] = useState(false);

    useEffect(() => { if (open) setName(""); }, [open]);

    const submit = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!name.trim()) return;
        setSaving(true);
        const res = await createWorkspaceApiV1TeamWorkspacesPost({ body: { name: name.trim() } }).catch(() => null);
        if (!res || res.error || !res.data) {
            setSaving(false);
            toast.error(detailFromError(res?.error, "Could not create the workspace"));
            return;
        }
        toast.success(`${res.data.name} created`);
        restartApp();
    };

    return (
        <Dialog open={open} onOpenChange={onOpenChange}>
            <DialogContent className="sm:max-w-md">
                <form onSubmit={submit} className="space-y-4">
                    <DialogHeader>
                        <DialogTitle>Add a workspace</DialogTitle>
                        <DialogDescription>
                            It starts empty, with you as its owner. You can switch between workspaces from the sidebar.
                        </DialogDescription>
                    </DialogHeader>
                    <div className="space-y-2">
                        <Label htmlFor="new-workspace-name">Workspace name</Label>
                        <Input
                            id="new-workspace-name"
                            value={name}
                            onChange={(e) => setName(e.target.value)}
                            maxLength={80}
                            placeholder="Client name"
                            autoFocus
                            required
                        />
                    </div>
                    <DialogFooter>
                        <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button>
                        <Button type="submit" disabled={saving || !name.trim()}>
                            {saving ? "Creating..." : "Create workspace"}
                        </Button>
                    </DialogFooter>
                </form>
            </DialogContent>
        </Dialog>
    );
}

/**
 * Whether YourVoiceOS's own invitations and role changes are on. They need
 * Dograh to own membership (local sign-in), which is how YourVoiceOS runs.
 */
export function teamFeaturesEnabled(access: AccessContextResponse | null | undefined): boolean {
    return !!access?.manages_membership && access.auth_provider === "local";
}

/**
 * Only Admins (admin or owner of the open workspace) add workspaces. With no
 * workspace open, anyone can, so nobody is locked out. The API checks too.
 */
export function canAddWorkspace(access: AccessContextResponse | null | undefined): boolean {
    if (!teamFeaturesEnabled(access)) return false;
    const role = access?.workspace?.role;
    return !role || role === "owner" || role === "admin";
}

/** YourVoiceOS shows no "Upgrade to Dograh Enterprise" notes. */
export const EnterpriseNotice: FC<{ children: ReactNode }> = () => null;

/** YourVoiceOS has no Dograh licence to show. */
export function LicenseSection() {
    return null;
}

export function inviteLink(token: string): string {
    const origin = typeof window === "undefined" ? "" : window.location.origin;
    return `${origin}/invite/${encodeURIComponent(token)}`;
}

async function copyText(text: string): Promise<boolean> {
    try {
        await navigator.clipboard.writeText(text);
        return true;
    } catch {
        return false;
    }
}

/**
 * The three roles YourVoiceOS offers, named like Retell's. Each is one of
 * Dograh's own roles (the API keeps them as admin, editor and viewer); the
 * workspace owner is an Admin who also owns the workspace.
 */
export const TEAM_ROLES = [
    {
        role: "admin",
        description: "Full control over workspace resources and members. Complete access to all features including billing, user management, and workspace settings.",
    },
    {
        role: "editor",
        description: "Can build, test and publish agents, run campaigns, and see full call details, transcripts and analytics. Cannot manage billing, members, phone numbers or credentials.",
    },
    {
        role: "viewer",
        description: "Read-only access to agents, call history, analytics and phone numbers. Cannot create, edit or delete anything, or open transcripts and recordings.",
    },
] as const;

const TEAM_ROLE_IDS: readonly string[] = TEAM_ROLES.map((r) => r.role);

export function roleDescription(role: string): string | undefined {
    if (role === "owner") return "Admin who created the workspace. Full control, including billing and members.";
    return TEAM_ROLES.find((r) => r.role === role)?.description;
}

/** Only Admin, Developer and Member can be given, plus the member's current role. */
function offeredRoles(roles: RoleInfo[], current?: string): RoleInfo[] {
    return roles.filter((r) => TEAM_ROLE_IDS.includes(r.role) || r.role === current);
}

/** The roles table, like Retell's Workspace > Roles. */
export const RolesSection: FC = () => (
    <PageSection title="Roles" description="What each role can do in this workspace.">
        <Table>
            <TableHeader>
                <TableRow>
                    <TableHead className="w-36">Role</TableHead>
                    <TableHead>Description</TableHead>
                </TableRow>
            </TableHeader>
            <TableBody>
                {TEAM_ROLES.map((r) => (
                    <TableRow key={r.role}>
                        <TableCell className="font-medium">{roleLabel(r.role)}</TableCell>
                        <TableCell className="whitespace-normal text-muted-foreground">{r.description}</TableCell>
                    </TableRow>
                ))}
            </TableBody>
        </Table>
    </PageSection>
);

export function MemberRoleSelect(props: {
    value: string; roles: RoleInfo[]; onChange: (value: string) => void; disabled?: boolean; ariaLabel?: string;
}) {
    const options = offeredRoles(props.roles, props.value).filter((r) => r.assignable || r.role === props.value);
    return (
        <Select value={props.value} onValueChange={props.onChange} disabled={props.disabled}>
            <SelectTrigger className="h-8 w-36" aria-label={props.ariaLabel}>
                <SelectValue />
            </SelectTrigger>
            <SelectContent>
                {options.map((r) => (
                    <SelectItem key={r.role} value={r.role} disabled={!r.assignable}>
                        {roleLabel(r.role)}
                    </SelectItem>
                ))}
            </SelectContent>
        </Select>
    );
}

export const changeMemberRole = (userId: number, role: string) =>
    changeMemberRoleApiV1TeamMembersUserIdPatch({ path: { user_id: userId }, body: { role } });

export const InvitationsSection: FC<{ roles: RoleInfo[] | null }> = ({ roles }) => {
    const { access } = useAccess();
    if (!teamFeaturesEnabled(access)) {
        return (
            <PageSection title="Invitations">
                <p className="text-sm text-muted-foreground">Invitations are not available with this sign-in method.</p>
            </PageSection>
        );
    }
    return <YourVoiceInvitations roles={roles} />;
};

const YourVoiceInvitations: FC<{ roles: RoleInfo[] | null }> = ({ roles }) => {
    const assignable = offeredRoles(roles ?? []).filter((r) => r.assignable);
    // Dograh's default: the least access, raised later if needed.
    const defaultRole = assignable.find((r) => r.role === "viewer")?.role ?? assignable.at(-1)?.role ?? "";
    const [email, setEmail] = useState("");
    const [role, setRole] = useState("");
    const [sending, setSending] = useState(false);
    const [pending, setPending] = useState<InvitationResponse[] | null>(null);
    const [loadError, setLoadError] = useState<string | null>(null);
    const [lastLink, setLastLink] = useState<{ email: string; link: string } | null>(null);
    const [busyId, setBusyId] = useState<number | null>(null);
    const [delivery, setDelivery] = useState<"email" | "link">("link");
    const [publicLinks, setPublicLinks] = useState(true);

    const load = useCallback(async () => {
        const res = await listInvitationsApiV1TeamInvitationsGet().catch(() => null);
        if (!res || res.error || !res.data) {
            setLoadError(detailFromError(res?.error, "Could not load invitations"));
            return;
        }
        setLoadError(null);
        setPending(res.data.invitations);
    }, []);

    useEffect(() => { void load(); }, [load]);
    useEffect(() => {
        invitationDeliveryApiV1TeamInvitationsDeliveryGet()
            .then((res) => {
                if (res.data?.delivery === "email") setDelivery("email");
                if (res.data?.public_links === false) setPublicLinks(false);
            })
            .catch(() => undefined);
    }, []);

    const chosenRole = role || defaultRole;

    const submit = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!email.trim() || !chosenRole) return;
        setSending(true);
        const res = await createInvitationApiV1TeamInvitationsPost({
            body: { email: email.trim(), role: chosenRole },
        }).catch(() => null);
        setSending(false);
        if (!res || res.error || !res.data) {
            toast.error(detailFromError(res?.error, "Could not send the invitation"));
            return;
        }
        if (res.data.delivery === "email" || !res.data.token) {
            setLastLink(null);
            setEmail("");
            toast.success(`Invitation sent to ${res.data.email}`);
            await load();
            return;
        }
        const link = inviteLink(res.data.token);
        setLastLink({ email: res.data.email, link });
        setEmail("");
        const copied = await copyText(link);
        toast.success(copied
            ? `Invitation link for ${res.data.email} copied. Send it to them.`
            : `Invitation created for ${res.data.email}. Copy the link below and send it to them.`);
        await load();
    };

    const revoke = async (invitation: InvitationResponse) => {
        setBusyId(invitation.id);
        const res = await revokeInvitationApiV1TeamInvitationsInvitationIdDelete({
            path: { invitation_id: invitation.id },
        }).catch(() => null);
        setBusyId(null);
        if (!res || res.error) {
            toast.error(detailFromError(res?.error, "Could not cancel the invitation"));
            return;
        }
        if (lastLink?.email === invitation.email) setLastLink(null);
        toast.success(`Invitation for ${invitation.email} cancelled`);
        await load();
    };

    return (
        <PageSection
            title="Invitations"
            description={delivery === "email"
                ? "We will email the invitation. The link expires in 7 days."
                : "Copy the invitation link and send it by email or WhatsApp. The link expires in 7 days."}
        >
            <form onSubmit={submit} className="flex flex-wrap items-end gap-3">
                <div className="min-w-56 flex-1 space-y-2">
                    <Label htmlFor="invite-email">Email</Label>
                    <Input
                        id="invite-email"
                        type="email"
                        placeholder="colleague@example.com"
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        required
                    />
                </div>
                <div className="space-y-2">
                    <Label htmlFor="invite-role">Role</Label>
                    <Select value={chosenRole} onValueChange={setRole} disabled={assignable.length === 0}>
                        <SelectTrigger id="invite-role" className="w-36" aria-label="Role for the invited member">
                            <SelectValue placeholder="Role" />
                        </SelectTrigger>
                        <SelectContent>
                            {assignable.map((r) => (
                                <SelectItem key={r.role} value={r.role}>{roleLabel(r.role)}</SelectItem>
                            ))}
                        </SelectContent>
                    </Select>
                </div>
                <Button type="submit" disabled={sending || !email.trim() || !chosenRole}>
                    {sending ? "Sending..." : "Send invitation"}
                </Button>
            </form>

            {delivery === "email" && !publicLinks && (
                <p role="status" className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-sm">
                    Invitation emails link to this computer&apos;s address (localhost), so they only open here.
                    Give the dashboard a public address to invite people elsewhere.
                </p>
            )}

            {lastLink && (
                <div className="space-y-2 rounded-lg border border-border bg-muted/40 p-3">
                    <p className="text-sm">Invitation link for <span className="font-medium">{lastLink.email}</span>. It is shown only once.</p>
                    <div className="flex gap-2">
                        <Input readOnly value={lastLink.link} aria-label="Invitation link" onFocus={(e) => e.currentTarget.select()} />
                        <Button
                            type="button"
                            variant="outline"
                            onClick={async () => {
                                if (await copyText(lastLink.link)) toast.success("Link copied");
                                else toast.error("Copy the link by hand");
                            }}
                        >
                            <Copy aria-hidden />Copy
                        </Button>
                    </div>
                </div>
            )}

            {loadError && <p role="alert" className="text-sm text-destructive">{loadError}</p>}
            {!pending && !loadError && <SpinLoader inline label="Loading invitations…" />}
            {pending && pending.length > 0 && (
                <Table>
                    <TableHeader>
                        <TableRow>
                            <TableHead>Pending invitation</TableHead>
                            <TableHead>Role</TableHead>
                            <TableHead>Expires</TableHead>
                            <TableHead className="w-12" />
                        </TableRow>
                    </TableHeader>
                    <TableBody>
                        {pending.map((invitation) => (
                            <TableRow key={invitation.id}>
                                <TableCell className="font-medium">{invitation.email}</TableCell>
                                <TableCell>{roleLabel(invitation.role)}</TableCell>
                                <TableCell className="text-muted-foreground">
                                    {new Date(invitation.expires_at).toLocaleDateString()}
                                </TableCell>
                                <TableCell>
                                    <Button
                                        variant="ghost"
                                        size="icon"
                                        disabled={busyId === invitation.id}
                                        onClick={() => revoke(invitation)}
                                        aria-label={`Cancel invitation for ${invitation.email}`}
                                    >
                                        <Trash2 className="size-4" />
                                    </Button>
                                </TableCell>
                            </TableRow>
                        ))}
                    </TableBody>
                </Table>
            )}
            {pending && pending.length === 0 && (
                <p className="text-sm text-muted-foreground">No pending invitations.</p>
            )}
        </PageSection>
    );
};

function Heading({ invitation, title }: { invitation: InvitationLookupResponse; title?: string }) {
    const description = roleDescription(invitation.role);
    return (
        <div className="space-y-2 text-center">
            <h1 className="text-2xl font-semibold tracking-tight">{title ?? `Join ${invitation.workspace_name}`}</h1>
            <p className="text-sm leading-6 text-muted-foreground">
                {invitation.invited_by_email ?? "A workspace admin"} invited you to join{" "}
                <span className="font-medium text-foreground">{invitation.workspace_name}</span> as{" "}
                <span className="font-medium text-foreground">{roleLabel(invitation.role)}</span>.
            </p>
            {description && <p className="text-xs leading-5 text-muted-foreground">{description}</p>}
        </div>
    );
}

function LockedEmail({ email }: { email: string }) {
    return (
        <div className="space-y-2">
            <Label htmlFor="invite-email-locked">Email</Label>
            <Input id="invite-email-locked" type="email" value={email} readOnly disabled autoComplete="username" />
        </div>
    );
}

function PasswordInput(props: {
    id: string; value: string; onChange: (v: string) => void; autoComplete: string; placeholder?: string; minLength?: number;
}) {
    const [shown, setShown] = useState(false);
    return (
        <div className="relative">
            <Input
                id={props.id}
                type={shown ? "text" : "password"}
                autoComplete={props.autoComplete}
                placeholder={props.placeholder}
                minLength={props.minLength}
                value={props.value}
                onChange={(e) => props.onChange(e.target.value)}
                className="pr-10"
                required
            />
            <button
                type="button"
                onClick={() => setShown((v) => !v)}
                className="absolute inset-y-0 right-0 flex w-10 items-center justify-center text-muted-foreground hover:text-foreground"
                aria-label={shown ? "Hide password" : "Show password"}
            >
                {shown ? <EyeOff className="size-4" aria-hidden /> : <Eye className="size-4" aria-hidden />}
            </button>
        </div>
    );
}

const MIN_PASSWORD = 8;

/**
 * The page an invitation link opens. Nobody enters the workspace without a
 * password: a new person sets one (sign up), someone with an account signs
 * in with theirs, then they join and land in the dashboard.
 */
export const AcceptInvitation: FC<{ token: string }> = ({ token }) => {
    const { user, loading: authLoading, logout } = useAuth();
    const [invitation, setInvitation] = useState<InvitationLookupResponse | null>(null);
    const [error, setError] = useState<string | null>(null);
    const [name, setName] = useState("");
    const [password, setPassword] = useState("");
    const [confirm, setConfirm] = useState("");
    const [formError, setFormError] = useState<string | null>(null);
    const [busy, setBusy] = useState(false);

    useEffect(() => {
        lookupInvitationApiV1TeamInvitationsLookupGet({ query: { token } })
            .then((res) => {
                if (res.error || !res.data) setError(detailFromError(res.error, "This invitation link is not valid."));
                else setInvitation(res.data);
            })
            .catch(() => setError("Could not open this invitation. Please try again."));
    }, [token]);

    // They joined, but may have to use another address: a white-label
    // customer's people have a panel of their own.
    const open = async (accessToken: string, account: unknown, workspaceName: string) => {
        try {
            await startSession(accessToken, account);
        } catch (err) {
            setError(`You joined ${workspaceName}. ${err instanceof Error ? err.message : "Please sign in."}`);
            return;
        }
        finish(workspaceName);
    };

    const finish = (workspaceName: string) => {
        toast.success(`You joined ${workspaceName}`);
        window.location.href = "/after-sign-in";
    };

    const accept = async (session?: { token: string; user: unknown }) => {
        setBusy(true);
        const res = await acceptInvitationApiV1TeamInvitationsAcceptPost({
            body: { token },
            ...(session ? { headers: { Authorization: `Bearer ${session.token}` } } : {}),
        }).catch(() => null);
        if (!res || res.error || !res.data) {
            setBusy(false);
            toast.error(detailFromError(res?.error, "Could not accept the invitation"));
            return;
        }
        if (session) await open(session.token, session.user, res.data.name);
        else finish(res.data.name);
    };

    const signInAndAccept = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!invitation) return;
        setFormError(null);
        setBusy(true);
        const res = await loginApiV1AuthLoginPost({ body: { email: invitation.email, password } }).catch(() => null);
        if (!res || res.error || !res.data) {
            setBusy(false);
            setFormError(detailFromError(res?.error, "Wrong email or password"));
            return;
        }
        await accept({ token: res.data.token, user: res.data.user });
    };

    const createAccount = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!invitation) return;
        setFormError(null);
        if (password.length < MIN_PASSWORD) {
            setFormError(`Use at least ${MIN_PASSWORD} characters.`);
            return;
        }
        if (password !== confirm) {
            setFormError("The two passwords don't match.");
            return;
        }
        setBusy(true);
        const res = await signupWithInvitationApiV1TeamInvitationsSignupPost({
            body: { token, password, name: name.trim() || null },
        }).catch(() => null);
        if (!res || res.error || !res.data) {
            setBusy(false);
            setFormError(detailFromError(res?.error, "Could not create your account"));
            return;
        }
        await open(res.data.token, res.data.user, invitation.workspace_name);
    };

    if (error) {
        return (
            <div className="space-y-2 text-center">
                <h1 className="text-2xl font-semibold tracking-tight">Workspace invitation</h1>
                <p role="alert" className="text-sm leading-6 text-muted-foreground">{error}</p>
            </div>
        );
    }
    if (!invitation || authLoading) return <SpinLoader inline label="Opening invitation…" />;

    const signedInEmail = (user as { email?: string } | null)?.email?.toLowerCase();

    if (user && signedInEmail === invitation.email.toLowerCase()) {
        return (
            <div className="space-y-6">
                <Heading invitation={invitation} />
                <Button className="w-full" disabled={busy} onClick={() => accept()}>
                    {busy ? "Joining..." : `Join ${invitation.workspace_name}`}
                </Button>
            </div>
        );
    }

    if (user) {
        return (
            <div className="space-y-6">
                <Heading invitation={invitation} />
                <p className="text-center text-sm text-muted-foreground">
                    You are signed in as {signedInEmail ?? "another account"}. Sign out, then open this link again
                    to join as {invitation.email}.
                </p>
                <Button className="w-full" variant="outline" onClick={async () => {
                    await logout();
                    window.location.reload();
                }}>
                    Sign out
                </Button>
            </div>
        );
    }

    const errorLine = formError && <p role="alert" className="text-sm text-destructive">{formError}</p>;

    if (invitation.account_exists) {
        return (
            <form onSubmit={signInAndAccept} className="space-y-5">
                <Heading invitation={invitation} title="Sign in to join" />
                <LockedEmail email={invitation.email} />
                <div className="space-y-2">
                    <div className="flex items-center justify-between">
                        <Label htmlFor="invite-password">Password</Label>
                        <a href="/auth/forgot-password" className="text-xs text-primary underline-offset-4 hover:underline">
                            Forgot password?
                        </a>
                    </div>
                    <PasswordInput id="invite-password" autoComplete="current-password"
                        placeholder="Enter your password" value={password} onChange={setPassword} />
                </div>
                {errorLine}
                <Button type="submit" className="w-full" disabled={busy || !password}>
                    {busy ? "Signing in..." : "Sign in and join"}
                </Button>
            </form>
        );
    }

    return (
        <form onSubmit={createAccount} className="space-y-5">
            <Heading invitation={invitation} title="Create your account" />
            <LockedEmail email={invitation.email} />
            <div className="space-y-2">
                <Label htmlFor="invite-name">Your name</Label>
                <Input id="invite-name" autoComplete="name" placeholder="Full name" value={name} onChange={(e) => setName(e.target.value)} />
            </div>
            <div className="space-y-2">
                <Label htmlFor="invite-new-password">Set a password</Label>
                <PasswordInput id="invite-new-password" autoComplete="new-password" minLength={MIN_PASSWORD}
                    placeholder={`At least ${MIN_PASSWORD} characters`} value={password} onChange={setPassword} />
            </div>
            <div className="space-y-2">
                <Label htmlFor="invite-confirm-password">Confirm password</Label>
                <PasswordInput id="invite-confirm-password" autoComplete="new-password"
                    placeholder="Type it again" value={confirm} onChange={setConfirm} />
            </div>
            {errorLine}
            <Button type="submit" className="w-full" disabled={busy || !password || !confirm}>
                {busy ? "Creating account..." : "Create account and join"}
            </Button>
            <p className="text-center text-xs text-muted-foreground">
                You&apos;ll sign in with {invitation.email} and this password from now on.
            </p>
        </form>
    );
};

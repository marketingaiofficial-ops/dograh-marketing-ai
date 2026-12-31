"""Which requests go in the audit log, and under what name (fork, add-only).

Every changing route is either in ``RULES`` or, with a reason, in
``NOT_LOGGED``. ``api/tests/test_yvos_audit.py`` fails for a route in neither,
so a Dograh update that adds one cannot slip past the log unnoticed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MODULES = {
    "agents": "Agents",
    "folders": "Folders",
    "tools": "Tools",
    "credentials": "Credentials",
    "providers": "Providers",
    "models": "Models",
    "telephony": "Telephony",
    "files": "Files",
    "recordings": "Recordings",
    "campaigns": "Campaigns",
    "api_keys": "API keys",
    "calls": "Call logs",
    "team": "Team",
    "workspace": "Workspace",
    "billing": "Billing",
    "account": "Sign-in",
    "platform": "Platform",
    "audit_logs": "Audit logs",
}

ACTIONS = {
    "created": "Created",
    "updated": "Updated",
    "deleted": "Deleted",
    "restored": "Restored",
    "published": "Published",
    "started": "Started",
    "paused": "Paused",
    "resumed": "Resumed",
    "synced": "Synced",
    "invited": "Invited",
    "joined": "Joined",
    "left": "Left",
    "signed_in": "Signed in",
    "password_changed": "Password changed",
    "suspended": "Suspended",
    "unsuspended": "Unsuspended",
    "blocked": "Blocked",
    "unblocked": "Unblocked",
    "exported": "Exported",
}

# Where an entry's id, workspace or person comes from.
PATH = "path"  # the {id} in the address
RESPONSE = "response"  # the reply, for something that did not exist before
ORG = "org"  # the workspace itself
ACTOR = "actor"  # the person doing it
SESSION = "session"  # the agent an AI builder conversation belongs to


@dataclass(frozen=True)
class Rule:
    method: str
    path: str
    module: str
    action: str
    # What to compare before and after (api/db/yvos_audit_client.py).
    kind: str | None = None
    id_from: str = PATH
    id_name: str = ""  # path parameter or reply field; found when left empty
    # Request fields to show when there is nothing to compare.
    body: tuple[str, ...] = ()
    # Which workspace's log: the caller's own, "customer" ({organization_id}
    # in the address, platform admins only) or a dotted reply field.
    org_from: str = ""
    # The reply names the person (they were not signed in yet).
    person_from_response: bool = False
    pattern: re.Pattern = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        regex = re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", self.path.rstrip("/"))
        object.__setattr__(self, "pattern", re.compile(f"^{regex}/?$"))


def _crud(module: str, kind: str, base: str, param: str, reply: str, **verbs: str):
    """Rules for the usual create, update and delete routes of one item."""
    item = f"{base}/{{{param}}}"
    for action, method in verbs.items():
        if action == "created":
            yield Rule(method, base, module, action, kind, RESPONSE, reply)
        else:
            yield Rule(method, item, module, action, kind)


_W = "/workflow"
_WF = "/workflow/{workflow_id}"
_TEL = "/organizations/telephony-configs"
_TC = f"{_TEL}/{{config_id}}"
_PC = "/model-connections/provider-connections"
_MC = "/model-connections/model-configurations"
_ADMIN = "/yvos/admin/customers/{organization_id}"
_SIM = "/yvos/workflows/{workflow_id}/simulator/cases"

RULES: tuple[Rule, ...] = (
    # Agents
    Rule("POST", f"{_W}/create/definition", "agents", "created", "agent", RESPONSE),
    Rule("POST", f"{_W}/create/template", "agents", "created", "agent", RESPONSE),
    Rule("POST", f"{_W}/templates/duplicate", "agents", "created", "agent", RESPONSE),
    Rule("POST", f"{_WF}/duplicate", "agents", "created", "agent", RESPONSE),
    Rule("PUT", _WF, "agents", "updated", "agent"),
    Rule("PUT", f"{_WF}/status", "agents", "updated", "agent"),
    Rule("PUT", f"{_WF}/folder", "agents", "updated", "agent"),
    Rule(
        "POST",
        f"{_WF}/publish",
        "agents",
        "published",
        "agent",
        body=("version_name", "change_description"),
    ),
    Rule(
        "PATCH",
        f"{_WF}/versions/{{definition_id}}/metadata",
        "agents",
        "updated",
        "agent",
        body=("version_name", "change_description"),
    ),
    Rule("POST", f"{_WF}/embed-token", "agents", "updated", "embed"),
    Rule("DELETE", f"{_WF}/embed-token", "agents", "updated", "embed"),
    *(
        Rule(
            "POST",
            f"{_W}/builder/{{session_id}}/{verb}",
            "agents",
            "updated",
            "agent",
            SESSION,
            "workflow_id",
        )
        for verb in ("save", "undo", "restore")
    ),
    *_crud("agents", "test_case", _SIM, "case_id", "id", created="POST"),
    *_crud("agents", "test_case", _SIM, "case_id", "id", updated="PUT"),
    *_crud("agents", "test_case", _SIM, "case_id", "id", deleted="DELETE"),
    *_crud(
        "folders",
        "folder",
        "/folder",
        "folder_id",
        "id",
        created="POST",
        updated="PUT",
        deleted="DELETE",
    ),
    # Tools, credentials, providers and models
    *_crud(
        "tools",
        "tool",
        "/tools",
        "tool_uuid",
        "tool_uuid",
        created="POST",
        updated="PUT",
        deleted="DELETE",
    ),
    Rule("POST", "/tools/{tool_uuid}/unarchive", "tools", "restored", "tool"),
    *_crud(
        "credentials",
        "credential",
        "/credentials",
        "credential_uuid",
        "uuid",
        created="POST",
        updated="PUT",
        deleted="DELETE",
    ),
    *_crud(
        "providers",
        "provider",
        _PC,
        "connection_uuid",
        "uuid",
        created="POST",
        updated="PATCH",
        deleted="DELETE",
    ),
    Rule(
        "POST",
        f"{_PC}/{{connection_uuid}}/restore",
        "providers",
        "restored",
        "provider",
    ),
    *_crud(
        "models",
        "model_configuration",
        _MC,
        "configuration_uuid",
        "uuid",
        created="POST",
        updated="PATCH",
        deleted="DELETE",
    ),
    Rule(
        "POST",
        f"{_MC}/{{configuration_uuid}}/restore",
        "models",
        "restored",
        "model_configuration",
    ),
    Rule(
        "PUT", "/model-connections/default", "models", "updated", "default_model", ORG
    ),
    # Telephony
    Rule("POST", _TEL, "telephony", "created", "telephony", RESPONSE),
    Rule("PUT", _TC, "telephony", "updated", "telephony"),
    Rule("DELETE", _TC, "telephony", "deleted", "telephony"),
    Rule("POST", f"{_TC}/set-default-outbound", "telephony", "updated", "telephony"),
    Rule("POST", f"{_TC}/reactivate", "telephony", "restored", "telephony"),
    *_crud(
        "telephony",
        "trunk",
        f"{_TC}/trunks",
        "trunk_id",
        "id",
        created="POST",
        updated="PUT",
        deleted="DELETE",
    ),
    *_crud(
        "telephony",
        "phone_number",
        f"{_TC}/phone-numbers",
        "phone_number_id",
        "id",
        created="POST",
        updated="PUT",
        deleted="DELETE",
    ),
    Rule(
        "POST",
        f"{_TC}/phone-numbers/{{phone_number_id}}/set-default-caller",
        "telephony",
        "updated",
        "phone_number",
    ),
    Rule("POST", f"{_TC}/phone-numbers/sync", "telephony", "synced", "telephony"),
    # Files and recordings
    Rule(
        "POST",
        "/knowledge-base/process-document",
        "files",
        "created",
        "document",
        RESPONSE,
        "document_uuid",
    ),
    Rule(
        "PUT",
        "/knowledge-base/documents/{document_uuid}/content",
        "files",
        "updated",
        "document",
    ),
    Rule(
        "DELETE",
        "/knowledge-base/documents/{document_uuid}",
        "files",
        "deleted",
        "document",
    ),
    Rule(
        "POST",
        "/workflow-recordings",
        "recordings",
        "created",
        "recording",
        RESPONSE,
        "recordings.id",
    ),
    Rule("PATCH", "/workflow-recordings/{id}", "recordings", "updated", "recording"),
    Rule(
        "DELETE",
        "/workflow-recordings/{recording_id}",
        "recordings",
        "deleted",
        "recording_by_name",
    ),
    # Campaigns
    Rule("POST", "/campaign/create", "campaigns", "created", "campaign", RESPONSE),
    Rule(
        "POST",
        "/campaign/{campaign_id}/redial",
        "campaigns",
        "created",
        "campaign",
        RESPONSE,
    ),
    Rule("PATCH", "/campaign/{campaign_id}", "campaigns", "updated", "campaign"),
    Rule("POST", "/campaign/{campaign_id}/start", "campaigns", "started", "campaign"),
    Rule("POST", "/campaign/{campaign_id}/pause", "campaigns", "paused", "campaign"),
    Rule("POST", "/campaign/{campaign_id}/resume", "campaigns", "resumed", "campaign"),
    # Keys
    Rule("POST", "/user/api-keys", "api_keys", "created", "api_key", RESPONSE),
    Rule("DELETE", "/user/api-keys/{api_key_id}", "api_keys", "deleted", "api_key"),
    Rule(
        "PUT",
        "/user/api-keys/{api_key_id}/reactivate",
        "api_keys",
        "restored",
        "api_key",
    ),
    Rule(
        "POST",
        "/user/service-keys",
        "api_keys",
        "created",
        id_from=RESPONSE,
        body=("name",),
    ),
    Rule("DELETE", "/user/service-keys/{service_key_id}", "api_keys", "deleted"),
    Rule(
        "PUT",
        "/user/service-keys/{service_key_id}/reactivate",
        "api_keys",
        "restored",
    ),
    # Calls
    Rule("DELETE", "/yvos/calls/{workflow_run_id}", "calls", "deleted", "call"),
    # Team
    Rule("POST", "/team/invitations", "team", "invited", "invitation", RESPONSE),
    Rule(
        "DELETE", "/team/invitations/{invitation_id}", "team", "deleted", "invitation"
    ),
    Rule("PATCH", "/team/members/{user_id}", "team", "updated", "member"),
    Rule("DELETE", "/organizations/members/{user_id}", "team", "deleted", "member"),
    Rule("POST", "/organizations/leave", "team", "left", "member", ACTOR),
    Rule(
        "POST",
        "/team/invitations/accept",
        "team",
        "joined",
        "member",
        ACTOR,
        org_from="id",
    ),
    Rule(
        "POST",
        "/team/invitations/signup",
        "team",
        "joined",
        "member",
        ACTOR,
        org_from="user.organization_id",
        person_from_response=True,
    ),
    # Workspace
    Rule(
        "POST",
        "/team/workspaces",
        "workspace",
        "created",
        "workspace",
        ORG,
        org_from="id",
    ),
    Rule("PATCH", "/organizations/current", "workspace", "updated", "workspace", ORG),
    Rule("DELETE", "/organizations/current", "workspace", "deleted", "workspace", ORG),
    Rule(
        "PUT",
        "/organizations/preferences",
        "workspace",
        "updated",
        "preferences",
        ORG,
    ),
    Rule("PUT", "/workspace/profile", "workspace", "updated", "workspace_profile", ORG),
    Rule(
        "POST",
        "/organizations/langfuse-credentials",
        "workspace",
        "updated",
        "langfuse",
        ORG,
    ),
    Rule(
        "DELETE",
        "/organizations/langfuse-credentials",
        "workspace",
        "updated",
        "langfuse",
        ORG,
    ),
    Rule("PUT", "/yvos/branding", "workspace", "updated", "org_settings", ORG),
    # Billing
    Rule("PUT", "/yvos/billing/profile", "billing", "updated", "billing_account", ORG),
    Rule(
        "POST",
        "/yvos/billing/topup",
        "billing",
        "started",
        id_from=ORG,
        body=("amount_paise",),
    ),
    Rule("POST", "/yvos/billing/topup/confirm", "billing", "updated", id_from=ORG),
    # Sign-in
    Rule(
        "POST",
        "/auth/login",
        "account",
        "signed_in",
        id_from=ACTOR,
        org_from="user.organization_id",
        person_from_response=True,
    ),
    *(
        Rule(
            "POST",
            f"/public/yvos/google/{step}",
            "account",
            "signed_in",
            id_from=ACTOR,
            org_from="user.organization_id",
            person_from_response=True,
        )
        for step in ("complete", "link")
    ),
    *(
        Rule(
            "POST",
            path,
            "account",
            "created",
            id_from=ACTOR,
            org_from="user.organization_id",
            person_from_response=True,
        )
        for path in ("/auth/signup", "/public/yvos/signup")
    ),
    Rule("POST", "/auth/change-password", "account", "password_changed", id_from=ACTOR),
    # Platform admin, in the customer's own log
    Rule(
        "POST",
        f"{_ADMIN}/billing",
        "billing",
        "updated",
        "billing_account",
        ORG,
        org_from="customer",
    ),
    Rule(
        "PUT",
        f"{_ADMIN}/plan",
        "billing",
        "updated",
        "billing_account",
        ORG,
        org_from="customer",
    ),
    Rule(
        "PUT",
        f"{_ADMIN}/terms",
        "billing",
        "updated",
        "customer_terms",
        ORG,
        org_from="customer",
    ),
    Rule(
        "POST",
        f"{_ADMIN}/adjust",
        "billing",
        "updated",
        id_from=ORG,
        body=("amount_paise", "note"),
        org_from="customer",
    ),
    Rule(
        "PUT",
        f"{_ADMIN}/provider-costs",
        "billing",
        "updated",
        "billing_account",
        ORG,
        org_from="customer",
    ),
    Rule(
        "POST",
        f"{_ADMIN}/suspend",
        "workspace",
        "suspended",
        id_from=ORG,
        org_from="customer",
    ),
    Rule(
        "POST",
        f"{_ADMIN}/unsuspend",
        "workspace",
        "unsuspended",
        id_from=ORG,
        org_from="customer",
    ),
    Rule(
        "PUT",
        f"{_ADMIN}/white-label",
        "workspace",
        "updated",
        "org_settings",
        ORG,
        org_from="customer",
    ),
    Rule(
        "POST",
        f"{_ADMIN}/platform-keys",
        "providers",
        "created",
        id_from=ORG,
        org_from="customer",
    ),
    Rule(
        "DELETE",
        f"{_ADMIN}/platform-keys/{{source_uuid}}",
        "providers",
        "deleted",
        id_from=ORG,
        org_from="customer",
    ),
    Rule(
        "POST",
        "/yvos/admin/users/{user_id}/login-as",
        "account",
        "signed_in",
        org_from="user.organization_id",
    ),
    Rule(
        "POST",
        "/yvos/admin/customers",
        "workspace",
        "created",
        "workspace",
        RESPONSE,
        "organization_id",
        org_from="organization_id",
    ),
    Rule(
        "POST",
        f"{_ADMIN}/owner-invitation",
        "team",
        "invited",
        id_from=ORG,
        body=("owner_email",),
        org_from="customer",
    ),
    # Platform admin, in the admin's own workspace log
    Rule(
        "POST",
        "/yvos/admin/users/{user_id}/block",
        "platform",
        "blocked",
        "platform_user",
    ),
    Rule(
        "POST",
        "/yvos/admin/users/{user_id}/unblock",
        "platform",
        "unblocked",
        "platform_user",
    ),
    Rule(
        "PUT",
        "/yvos/admin/users/{user_id}/platform-admin",
        "platform",
        "updated",
        "platform_user",
    ),
    Rule(
        "PUT",
        "/yvos/admin/google-sign-in",
        "platform",
        "updated",
        id_from=ACTOR,
    ),
    *_crud(
        "platform",
        "plan",
        "/yvos/admin/plans",
        "plan_id",
        "id",
        created="POST",
        updated="PUT",
    ),
    *_crud(
        "platform",
        "rate",
        "/yvos/admin/rates",
        "rate_id",
        "id",
        created="POST",
        updated="PUT",
        deleted="DELETE",
    ),
)

# Changing routes that are left out, and why.
_READ_ONLY = "looks something up or checks it; nothing is saved"
_IS_A_CALL = "makes a call or chat, which is listed in the call logs"
_NOT_A_PERSON = "used by callers, phone companies or payment services, not the team"
_UPLOAD = "prepares an upload; the file is logged when it is added"
_OWN_VIEW = "only affects the person's own screen or conversation"

NOT_LOGGED: dict[tuple[str, str], str] = {
    ("POST", f"{_W}/layout"): _READ_ONLY,
    ("POST", f"{_WF}/validate"): _READ_ONLY,
    ("POST", f"{_WF}/prompt-preview"): _READ_ONLY,
    ("POST", f"{_WF}/prompt-replay"): _READ_ONLY,
    ("POST", "/tools/{tool_uuid}/test"): _READ_ONLY,
    ("POST", "/tools/{tool_uuid}/mcp/refresh"): _READ_ONLY,
    ("POST", "/knowledge-base/search"): _READ_ONLY,
    ("POST", "/model-connections/resolve"): _READ_ONLY,
    ("POST", "/organizations/call-events/test"): _READ_ONLY,
    ("POST", "/workflow-recordings/transcribe"): _READ_ONLY,
    ("POST", f"{_WF}/create-draft"): "copies the live version; edits to it are logged",
    ("POST", f"{_WF}/runs"): _IS_A_CALL,
    ("POST", f"{_W}/ambient-noise/upload-url"): _UPLOAD,
    ("POST", "/knowledge-base/upload-url"): _UPLOAD,
    ("POST", "/workflow-recordings/upload-url"): _UPLOAD,
    ("POST", "/s3/presigned-upload-url"): _UPLOAD,
    ("DELETE", "/tts-cache"): "clears saved speech, which is made again when needed",
    ("DELETE", "/tts-cache/{entry_id}"): "clears saved speech, made again when needed",
    ("POST", "/telephony/initiate-call"): _IS_A_CALL,
    ("PUT", "/user/onboarding-state"): _OWN_VIEW,
    ("PUT", "/user/configurations/user"): _OWN_VIEW,
    ("POST", "/organizations/switch"): _OWN_VIEW,
    ("POST", "/yvos/sign-in-address"): _OWN_VIEW,
    ("POST", "/workspace/profile/skip"): _OWN_VIEW,
    ("POST", "/organizations/usage/mps-credits/purchase-url"): _READ_ONLY,
    ("POST", "/superuser/impersonate"): "only works with Stack sign-in, not used here",
    ("POST", "/yvos/admin/billing/sweep"): "charges finished calls, shown in billing",
}

# Address starts where every changing route is left out.
NOT_LOGGED_PREFIXES: dict[str, str] = {
    "/public/": _NOT_A_PERSON,
    "/telephony/": _NOT_A_PERSON,
    "/booking-helpers/": _NOT_A_PERSON,
    "/dograh-account/connect/": "connects a Dograh account, which we don't use",
    f"{_W}/builder/": f"{_OWN_VIEW}; saved agents are logged",
    f"{_WF}/text-chat/": _IS_A_CALL,
    "/yvos/workflows/{workflow_id}/simulator/runs/": _IS_A_CALL,
}


def find(method: str, path: str) -> tuple[Rule, dict[str, str]] | None:
    """The rule for a request (path without the /api/v1 prefix)."""
    for rule in RULES:
        if rule.method == method and (match := rule.pattern.match(path)):
            return rule, match.groupdict()
    return None


# Changes made by AI assistants through MCP and the AI builder:
# tool name -> (module, action, kind, argument with the id, reply field with
# the id, reply field that says it worked).
MCP_RULES = {
    "create_workflow": ("agents", "created", "agent", None, "workflow_id", "created"),
    "save_workflow": ("agents", "updated", "agent", "workflow_id", None, "saved"),
    "update_agent_settings": ("agents", "updated", "agent", "workflow_id", None, None),
    "create_tool": ("tools", "created", "tool", None, "tool_uuid", "created"),
    "update_tool": ("tools", "updated", "tool", "tool_uuid", None, "updated"),
}

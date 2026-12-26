"use client";

import { Check, ChevronsUpDown, Pencil, Plus } from "lucide-react";
import React, { useEffect, useState } from "react";
import { toast } from "sonner";

import { switchWorkspaceApiV1OrganizationsSwitchPost } from "@/client/sdk.gen";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { useAccess } from "@/context/AccessContext";
import { canAddWorkspace as canAddWorkspaceFor, CreateWorkspaceDialog } from "@/ee";
import { detailFromError } from "@/lib/apiError";
import { useAuth } from "@/lib/auth";
import type { LocalUser } from "@/lib/auth/types";
import { restartApp } from "@/lib/browserReload";

// YourVoiceOS: team chip for self-hosted (local auth) installs, shaped like
// the Stack team switcher that hosted Dograh shows. Local auth has exactly one
// organization per user and no team API, so this only shows the current team
// and lets the user give it a display name, kept in this browser. It changes
// nothing on the server.
//
// Someone who joined other workspaces through an invitation also sees those
// here and can switch to them. With only one workspace nothing changes.

const STORAGE_PREFIX = "yvos.teamName.";

export function defaultTeamName(user: Partial<LocalUser> | null | undefined): string {
  const base =
    user?.name?.trim() ||
    user?.displayName?.trim() ||
    user?.email?.split("@")[0]?.trim();
  return base ? `${base}'s Team` : "My Team";
}

function storageKey(user: Partial<LocalUser> | null | undefined): string {
  return `${STORAGE_PREFIX}${user?.organizationId ?? user?.id ?? "default"}`;
}

function readStoredName(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function LocalTeamSwitcher() {
  const { provider, user } = useAuth();
  const { access } = useAccess();
  const localUser = user as LocalUser | null | undefined;
  const workspaces = access?.workspaces ?? [];
  const multiple = workspaces.length > 1 && !!access?.workspace;
  // With several workspaces the session's organization may be an old one, so
  // key the name by the workspace actually selected on the server.
  const key = multiple
    ? `${STORAGE_PREFIX}${access!.workspace!.id}`
    : storageKey(localUser);
  const fallbackName = multiple ? access!.workspace!.name : defaultTeamName(localUser);
  const others = multiple
    ? workspaces.filter((w) => w.id !== access!.workspace!.id)
    : [];

  const switchTo = async (id: number) => {
    const res = await switchWorkspaceApiV1OrganizationsSwitchPost({
      body: { organization_id: id },
    }).catch(() => null);
    if (!res || res.error) {
      toast.error(detailFromError(res?.error, "Could not switch team"));
      return;
    }
    restartApp();
  };

  const [customName, setCustomName] = useState<string | null>(null);
  const [renameOpen, setRenameOpen] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);
  const canAddWorkspace = canAddWorkspaceFor(access);
  const [draft, setDraft] = useState("");

  useEffect(() => {
    setCustomName(readStoredName(key));
  }, [key]);

  if (provider === "stack" || !user) {
    return null;
  }

  const teamName = customName || fallbackName;
  const initial = teamName.trim().charAt(0).toUpperCase() || "T";

  const openRename = () => {
    setDraft(teamName);
    setRenameOpen(true);
  };

  const saveRename = () => {
    const value = draft.trim();
    try {
      if (!value || value === fallbackName) {
        window.localStorage.removeItem(key);
      } else {
        window.localStorage.setItem(key, value);
      }
    } catch {
      // Storage blocked (private mode): keep the name for this page view only.
    }
    setCustomName(value && value !== fallbackName ? value : null);
    setRenameOpen(false);
  };

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            variant="outline"
            className="h-9 w-full justify-between gap-2 px-2 font-normal"
            aria-label={`Team: ${teamName}`}
          >
            <span className="flex min-w-0 items-center gap-2">
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md border border-border bg-muted text-xs font-medium">
                {initial}
              </span>
              <span className="truncate text-sm">{teamName}</span>
            </span>
            <ChevronsUpDown className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="w-[var(--radix-dropdown-menu-trigger-width)] min-w-56">
          <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">
            Teams
          </DropdownMenuLabel>
          <DropdownMenuItem className="gap-2" onSelect={(e) => e.preventDefault()}>
            <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded border border-border bg-muted text-[10px] font-medium">
              {initial}
            </span>
            <span className="min-w-0 flex-1 truncate">{teamName}</span>
            <Check className="h-4 w-4 shrink-0" />
          </DropdownMenuItem>
          {others.map((w) => (
            <DropdownMenuItem key={w.id} className="gap-2" onSelect={() => void switchTo(w.id)}>
              <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded border border-border bg-muted text-[10px] font-medium">
                {w.name.trim().charAt(0).toUpperCase() || "T"}
              </span>
              <span className="min-w-0 flex-1 truncate">{w.name}</span>
            </DropdownMenuItem>
          ))}
          <DropdownMenuSeparator />
          <DropdownMenuItem className="gap-2" onSelect={openRename}>
            <Pencil className="h-4 w-4" />
            Rename team
          </DropdownMenuItem>
          {canAddWorkspace && (
            <DropdownMenuItem className="gap-2" onSelect={() => setCreateOpen(true)}>
              <Plus className="h-4 w-4" />
              Add workspace
            </DropdownMenuItem>
          )}
        </DropdownMenuContent>
      </DropdownMenu>

      {canAddWorkspace && (
        <CreateWorkspaceDialog open={createOpen} onOpenChange={setCreateOpen} />
      )}

      <Dialog open={renameOpen} onOpenChange={setRenameOpen}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>Rename team</DialogTitle>
          </DialogHeader>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              saveRename();
            }}
            className="space-y-4"
          >
            <Input
              autoFocus
              value={draft}
              maxLength={60}
              onChange={(e) => setDraft(e.target.value)}
              aria-label="Team name"
            />
            <DialogFooter>
              <Button type="button" variant="ghost" onClick={() => setRenameOpen(false)}>
                Cancel
              </Button>
              <Button type="submit">Save</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}

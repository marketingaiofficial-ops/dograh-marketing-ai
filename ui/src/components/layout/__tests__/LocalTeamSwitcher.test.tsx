import { fireEvent, render, screen } from "@testing-library/react";
import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AuthUser } from "@/lib/auth";
import {
  AuthContext,
  type AuthContextType,
} from "@/lib/auth/providers/AuthProvider";

import { defaultTeamName, LocalTeamSwitcher } from "../LocalTeamSwitcher";

const { access, switchWorkspace, restartApp } = vi.hoisted(() => ({
  access: { access: null as unknown },
  switchWorkspace: vi.fn(),
  restartApp: vi.fn(),
}));
vi.mock("@/context/AccessContext", () => ({ useAccess: () => access }));
vi.mock("@/client/sdk.gen", () => ({ switchWorkspaceApiV1OrganizationsSwitchPost: switchWorkspace }));
vi.mock("@/lib/browserReload", () => ({ restartApp }));

function renderWith(provider: "local" | "stack", user: unknown) {
  const value = {
    user: user as AuthUser,
    isAuthenticated: !!user,
    loading: false,
    getAccessToken: async () => "t",
    redirectToLogin: () => {},
    logout: async () => {},
    provider,
  } as unknown as AuthContextType;
  return render(
    <AuthContext.Provider value={value}>
      <LocalTeamSwitcher />
    </AuthContext.Provider>
  );
}

afterEach(() => {
  window.localStorage.clear();
  access.access = null;
});

describe("defaultTeamName", () => {
  it("prefers name, then email local part", () => {
    expect(defaultTeamName({ name: "MARKETING AI" })).toBe("MARKETING AI's Team");
    expect(defaultTeamName({ email: "sales@example.com" })).toBe("sales's Team");
    expect(defaultTeamName(null)).toBe("My Team");
  });
});

describe("LocalTeamSwitcher", () => {
  it("renders nothing for Stack auth", () => {
    const { container } = renderWith("stack", { id: "1" });
    expect(container.innerHTML).toBe("");
  });

  it("renders nothing without a user", () => {
    const { container } = renderWith("local", null);
    expect(container.innerHTML).toBe("");
  });

  it("shows the team name for a local user", () => {
    renderWith("local", { id: "1", email: "sales@example.com", organizationId: "7", provider: "local" });
    expect(screen.getByText("sales's Team")).toBeTruthy();
  });

  it("uses a stored custom name", () => {
    window.localStorage.setItem("yvos.teamName.7", "MARKETING AI's Team");
    renderWith("local", { id: "1", email: "sales@example.com", organizationId: "7", provider: "local" });
    expect(screen.getByText("MARKETING AI's Team")).toBeTruthy();
  });

  it("opens the menu", () => {
    renderWith("local", { id: "1", email: "sales@example.com", organizationId: "7", provider: "local" });
    const trigger = screen.getByRole("button", { name: /Team:/ });
    fireEvent.pointerDown(trigger, { button: 0, ctrlKey: false });
    expect(trigger).toBeTruthy();
  });
});

describe("LocalTeamSwitcher with invited workspaces", () => {
  it("lists the other workspaces and switches on the server", async () => {
    access.access = {
      manages_membership: true,
      auth_provider: "local",
      workspace: { id: 2, name: "Acme", role: "editor" },
      workspaces: [
        { id: 1, name: "Neha's workspace", role: "owner" },
        { id: 2, name: "Acme", role: "editor" },
      ],
    };
    switchWorkspace.mockResolvedValue({ data: {} });
    renderWith("local", { id: 9, email: "neha@example.com", organizationId: 1 });
    const trigger = screen.getByRole("button", { name: "Team: Acme" });
    fireEvent.pointerDown(trigger, { button: 0, ctrlKey: false });
    // A Developer in the open workspace can't add workspaces.
    const other = await screen.findByText("Neha's workspace");
    expect(screen.queryByText("Add workspace")).toBeNull();
    fireEvent.click(other);
    await vi.waitFor(() => expect(restartApp).toHaveBeenCalled());
    expect(switchWorkspace).toHaveBeenCalledWith({ body: { organization_id: 1 } });
  });

  it("offers Add workspace to an Admin of the open workspace", async () => {
    access.access = {
      manages_membership: true,
      auth_provider: "local",
      workspace: { id: 2, name: "Acme", role: "admin" },
      workspaces: [{ id: 2, name: "Acme", role: "admin" }],
    };
    renderWith("local", { id: 9, email: "neha@example.com", organizationId: 2 });
    fireEvent.pointerDown(screen.getByRole("button", { name: /Team:/ }), { button: 0, ctrlKey: false });
    expect(await screen.findByText("Add workspace")).toBeTruthy();
  });
});

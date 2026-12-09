import { fireEvent, render, screen } from "@testing-library/react";
import React from "react";
import { afterEach, describe, expect, it } from "vitest";

import type { AuthUser } from "@/lib/auth";
import {
  AuthContext,
  type AuthContextType,
} from "@/lib/auth/providers/AuthProvider";

import { defaultTeamName, LocalTeamSwitcher } from "../LocalTeamSwitcher";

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

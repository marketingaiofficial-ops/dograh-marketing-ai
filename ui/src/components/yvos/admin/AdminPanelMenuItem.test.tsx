import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DropdownMenu, DropdownMenuContent, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";

import { AdminPanelMenuItem } from "./AdminPanelMenuItem";

const mocks = vi.hoisted(() => ({ me: vi.fn() }));
vi.mock("@/client/sdk.gen", () => ({ getAuthUserApiV1UserAuthUserGet: mocks.me }));

const show = () =>
    render(
        <DropdownMenu open>
            <DropdownMenuTrigger>me</DropdownMenuTrigger>
            <DropdownMenuContent><AdminPanelMenuItem /></DropdownMenuContent>
        </DropdownMenu>,
    );

describe("admin panel link in the profile menu", () => {
    beforeEach(() => vi.clearAllMocks());

    it("is there for a platform admin", async () => {
        mocks.me.mockResolvedValue({ data: { is_superuser: true } });
        show();
        expect((await screen.findByRole("menuitem", { name: "Admin panel" })).getAttribute("href")).toBe("/admin");
    });

    it.each([
        ["a customer", () => Promise.resolve({ data: { is_superuser: false } })],
        ["a failed check", () => Promise.reject(new Error("offline"))],
    ])("stays hidden for %s", async (_who, answer) => {
        mocks.me.mockImplementation(answer);
        show();
        await waitFor(() => expect(mocks.me).toHaveBeenCalled());
        expect(screen.queryByText("Admin panel")).toBeNull();
    });
});

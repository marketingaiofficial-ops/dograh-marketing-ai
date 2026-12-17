import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import AdminOverviewPage from "@/app/admin/page";

import { AdminShell } from "./AdminShell";

const mocks = vi.hoisted(() => ({
    authUser: vi.fn(),
    overview: vi.fn(),
}));

vi.mock("next/navigation", () => ({ usePathname: () => "/admin" }));

vi.mock("@/lib/auth", () => ({
    useAuth: () => ({ user: { id: 1 }, loading: false, redirectToLogin: vi.fn() }),
}));

vi.mock("@/client/sdk.gen", () => ({
    getAuthUserApiV1UserAuthUserGet: mocks.authUser,
    adminOverviewApiV1YvosAdminOverviewGet: mocks.overview,
}));

const overview = {
    workspaces: 4,
    users: 6,
    new_users_this_month: 2,
    new_workspaces_this_month: 1,
    live_calls: 3,
    calls_today: { calls: 5, seconds: 300 },
    calls_week: { calls: 12, seconds: 900 },
    calls_month: { calls: 40, seconds: 3600 },
    daily: [
        { day: "2026-12-16", calls: 2, seconds: 120 },
        { day: "2026-12-17", calls: 5, seconds: 300 },
    ],
    billing_enabled: 1,
    wallet_total_paise: 50000,
    paused: 0,
    low_balance: 0,
    suspended: 1,
    topups_this_month_paise: 100000,
    charged_this_month_paise: 2500,
    invoiced_this_month_paise: 118000,
};

describe("admin panel", () => {
    beforeEach(() => {
        vi.clearAllMocks();
        mocks.overview.mockResolvedValue({ data: overview });
    });

    it("keeps people who are not platform admins out", async () => {
        mocks.authUser.mockResolvedValue({ data: { is_superuser: false } });
        render(<AdminShell><p>secret</p></AdminShell>);
        expect(await screen.findByText("Platform admins only")).toBeTruthy();
        expect(screen.queryByText("secret")).toBeNull();
    });

    it("shows its own sidebar and the platform overview to an admin", async () => {
        mocks.authUser.mockResolvedValue({ data: { is_superuser: true } });
        render(<AdminShell><AdminOverviewPage /></AdminShell>);
        expect(await screen.findByText("Admin panel")).toBeTruthy();
        for (const item of ["Customers", "Plans", "Users", "Calls", "System"]) {
            expect(screen.getAllByRole("link", { name: item }).length).toBeGreaterThan(0);
        }
        expect(await screen.findByText("Live calls now")).toBeTruthy();
        expect(screen.getByText("40")).toBeTruthy();
        expect(screen.getByRole("img", { name: "Calls per day" })).toBeTruthy();
    });
});

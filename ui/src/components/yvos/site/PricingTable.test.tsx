import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { planPrice, PLANS } from "./plans";
import { PricingTable } from "./PricingTable";

describe("PricingTable", () => {
    it("shows monthly prices first and ten months' price for a year", () => {
        render(<PricingTable email="hello@example.com" gstPercent={18} />);
        const growth = screen.getByRole("region", { name: "Growth plan" });
        expect(within(growth).getByText("₹7,999")).toBeTruthy();
        fireEvent.click(screen.getByRole("button", { name: /yearly/i }));
        expect(within(growth).getByText("₹6,666")).toBeTruthy();
        expect(within(growth).getByText("₹79,990 billed once a year")).toBeTruthy();
    });

    it("sends plan requests to the contact address, or to sign-up without one", () => {
        const { unmount } = render(<PricingTable email="hello@example.com" gstPercent={18} />);
        expect(screen.getByRole("link", { name: "Get Starter" }).getAttribute("href")).toMatch(/^mailto:hello@example\.com/);
        unmount();
        render(<PricingTable gstPercent={18} />);
        expect(screen.getByRole("link", { name: "Get Starter" }).getAttribute("href")).toBe("/auth/signup");
        expect(screen.queryByRole("link", { name: "Contact us" })).toBeNull();
    });

    it("charges less per included minute than for extra ones, and less on bigger plans", () => {
        const rates = PLANS.map((plan) => planPrice(plan, false).perMinute);
        expect([...rates].sort((a, b) => b - a)).toEqual(rates);
        PLANS.forEach((plan, i) => expect(rates[i]).toBeLessThan(plan.extraMinute));
    });
});

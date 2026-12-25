import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { PublicPage } from "./PublicPage";

describe("PublicPage", () => {
    it("links to pricing only while the pricing page is on", () => {
        const { rerender } = render(<PublicPage site={{ enabled: true, pricing: false }}>text</PublicPage>);
        expect(screen.queryByRole("link", { name: "Pricing" })).toBeNull();
        expect(screen.getByRole("link", { name: "Privacy" })).toBeTruthy();
        rerender(<PublicPage site={{ enabled: true, pricing: true }}>text</PublicPage>);
        expect(screen.getByRole("link", { name: "Pricing" })).toBeTruthy();
    });
});

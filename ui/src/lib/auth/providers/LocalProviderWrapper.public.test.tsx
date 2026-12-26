import { render, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { LocalProviderWrapper } from "./LocalProviderWrapper";

async function visitSignedOut(pathname: string) {
    const location = { pathname, href: pathname };
    vi.stubGlobal("location", location);
    const fetchMock = vi.fn(async () => new Response("{}", { status: 401 }));
    vi.stubGlobal("fetch", fetchMock);
    render(<LocalProviderWrapper><p>page</p></LocalProviderWrapper>);
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    await new Promise((resolve) => setTimeout(resolve, 0));
    return location.href;
}

describe("LocalProviderWrapper without a session", () => {
    afterEach(() => vi.unstubAllGlobals());

    it.each(["/pricing", "/privacy", "/terms", "/invite/token"])("stays on %s", async (path) => {
        expect(await visitSignedOut(path)).toBe(path);
    });

    it.each(["/workflow", "/pricing/other"])("sends %s to sign-in", async (path) => {
        expect(await visitSignedOut(path)).toBe("/auth/login");
    });
});

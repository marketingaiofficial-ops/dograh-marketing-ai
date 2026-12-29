import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LoginForm } from "./LoginForm";

const mocks = vi.hoisted(() => ({ useBrand: vi.fn() }));
vi.mock("@/client/sdk.gen", () => ({ loginApiV1AuthLoginPost: vi.fn() }));
vi.mock("@/components/auth/AuthEnterpriseCTA", () => ({ AuthEnterpriseCTA: () => null }));
vi.mock("@/components/auth/AuthShell", () => ({ AuthShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock("@/components/yvos/ForgotPasswordLink", () => ({ ForgotPasswordLink: () => null }));
vi.mock("@/components/yvos/GoogleButton", () => ({ GoogleButton: () => null }));
vi.mock("@/components/yvos/BrandingContext", () => ({ useBrand: mocks.useBrand }));

const button = () => screen.queryByRole("link", { name: "Sign up" });

describe("sign-up button on the sign-in page", () => {
  beforeEach(() => mocks.useBrand.mockReturnValue({ brand: null, ready: true }));

  it("shows on our own address when sign-up is on", () => {
    render(<LoginForm signupEnabled />);
    expect(button()?.getAttribute("href")).toBe("/auth/signup");
  });

  it("is hidden when the platform closed sign-up", () => {
    render(<LoginForm signupEnabled={false} />);
    expect(button()).toBeNull();
  });

  it("follows the white-label customer's choice on their address", () => {
    mocks.useBrand.mockReturnValue({ brand: { brand_name: "Acme", allow_signup: true }, ready: true });
    const { rerender } = render(<LoginForm signupEnabled />);
    expect(button()).toBeTruthy();
    mocks.useBrand.mockReturnValue({ brand: { brand_name: "Acme", allow_signup: false }, ready: true });
    rerender(<LoginForm signupEnabled />);
    expect(button()).toBeNull();
    // Not known yet: no flash of a button that goes away.
    mocks.useBrand.mockReturnValue({ brand: null, ready: false });
    rerender(<LoginForm signupEnabled />);
    expect(button()).toBeNull();
  });
});

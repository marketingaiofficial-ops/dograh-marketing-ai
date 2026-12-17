"use client";

// YourVoiceOS (fork, add-only): choose a new password from an emailed link.

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import {
  passwordResetCheckApiV1PublicYvosPasswordResetCheckGet,
  passwordResetConfirmApiV1PublicYvosPasswordResetConfirmPost,
} from "@/client/sdk.gen";
import { AuthShell } from "@/components/auth/AuthShell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

const MIN_LENGTH = 8;

function ResetPasswordForm() {
  const token = useSearchParams().get("token") ?? "";
  const [state, setState] = useState<"checking" | "valid" | "invalid" | "done">(
    token ? "checking" : "invalid",
  );
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!token) return;
    let active = true;
    passwordResetCheckApiV1PublicYvosPasswordResetCheckGet({ query: { token } })
      .then((res) => {
        if (active) setState(res.data?.available ? "valid" : "invalid");
      })
      .catch(() => {
        if (active) setState("invalid");
      });
    return () => {
      active = false;
    };
  }, [token]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (password.length < MIN_LENGTH) {
      setError(`Use at least ${MIN_LENGTH} characters.`);
      return;
    }
    if (password !== confirm) {
      setError("The two passwords don't match.");
      return;
    }
    setLoading(true);
    try {
      const res = await passwordResetConfirmApiV1PublicYvosPasswordResetConfirmPost({
        body: { token, password },
      });
      if (res.error) {
        const detail = (res.error as { detail?: string })?.detail;
        setError(typeof detail === "string" ? detail : "Could not change the password.");
        return;
      }
      setState("done");
    } catch {
      setError("Could not change the password. Try again.");
    } finally {
      setLoading(false);
    }
  };

  if (state === "checking") {
    return <p className="text-center text-sm text-muted-foreground">Checking your link...</p>;
  }

  if (state === "invalid") {
    return (
      <div className="space-y-4 text-center text-sm">
        <p>This reset link has expired or was already used.</p>
        <Button asChild className="w-full">
          <Link href="/auth/forgot-password">Send a new link</Link>
        </Button>
      </div>
    );
  }

  if (state === "done") {
    return (
      <div className="space-y-4 text-center text-sm" role="status">
        <p>Your password is changed and every device was signed out.</p>
        <Button asChild className="w-full">
          <Link href="/auth/login">Sign in</Link>
        </Button>
      </div>
    );
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div className="space-y-2">
        <Label htmlFor="password">New password</Label>
        <Input
          id="password"
          type="password"
          autoComplete="new-password"
          placeholder={`At least ${MIN_LENGTH} characters`}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
        />
      </div>
      <div className="space-y-2">
        <Label htmlFor="confirm">Confirm new password</Label>
        <Input
          id="confirm"
          type="password"
          autoComplete="new-password"
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
          required
        />
      </div>
      {error && (
        <p className="text-sm text-destructive" role="alert">
          {error}
        </p>
      )}
      <Button type="submit" className="w-full" disabled={loading}>
        {loading ? "Saving..." : "Set new password"}
      </Button>
    </form>
  );
}

export default function ResetPasswordPage() {
  return (
    <AuthShell>
      <div className="space-y-1.5 text-center">
        <h1 className="text-2xl font-semibold tracking-tight">Choose a new password</h1>
      </div>
      <Suspense fallback={null}>
        <ResetPasswordForm />
      </Suspense>
    </AuthShell>
  );
}

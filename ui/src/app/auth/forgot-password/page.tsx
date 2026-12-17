"use client";

// YourVoiceOS (fork, add-only): ask for a password reset link by email.

import Link from "next/link";
import { useState } from "react";

import { passwordResetRequestApiV1PublicYvosPasswordResetRequestPost } from "@/client/sdk.gen";
import { AuthShell } from "@/components/auth/AuthShell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [loading, setLoading] = useState(false);
  const [sent, setSent] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await passwordResetRequestApiV1PublicYvosPasswordResetRequestPost({
        body: { email },
      });
      if (res.error) {
        const detail = (res.error as { detail?: string })?.detail;
        setError(typeof detail === "string" ? detail : "Could not send the email. Try again.");
        return;
      }
      setSent(email);
    } catch {
      setError("Could not send the email. Try again.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <AuthShell>
      <div className="space-y-1.5 text-center">
        <h1 className="text-2xl font-semibold tracking-tight">Reset your password</h1>
        <p className="text-sm text-muted-foreground">
          {sent
            ? "Check your inbox"
            : "Enter your email and we'll send you a link to choose a new password"}
        </p>
      </div>

      {sent ? (
        <div className="space-y-4 text-sm" role="status">
          <p>
            If <strong>{sent}</strong> has an account, a reset link is on its way. It works
            once, for 30 minutes. Check spam if you don&apos;t see it in a minute.
          </p>
          <Button variant="outline" className="w-full" onClick={() => setSent(null)}>
            Use a different email
          </Button>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="email">Email</Label>
            <Input
              id="email"
              type="email"
              placeholder="you@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </div>
          {error && (
            <p className="text-sm text-destructive" role="alert">
              {error}
            </p>
          )}
          <Button type="submit" className="w-full" disabled={loading}>
            {loading ? "Sending..." : "Send reset link"}
          </Button>
        </form>
      )}

      <p className="text-center text-sm text-muted-foreground">
        <Link href="/auth/login" className="text-primary underline-offset-4 hover:underline">
          Back to sign in
        </Link>
      </p>
    </AuthShell>
  );
}

"use client";

// YourVoiceOS (fork, add-only): "Forgot password?" on the sign-in form.
// Shown only when the server can email reset links (SMTP set up).

import Link from "next/link";
import { useEffect, useState } from "react";

import { passwordResetAvailableApiV1PublicYvosPasswordResetGet } from "@/client/sdk.gen";

export function ForgotPasswordLink() {
  const [available, setAvailable] = useState(false);

  useEffect(() => {
    let active = true;
    passwordResetAvailableApiV1PublicYvosPasswordResetGet()
      .then((res) => {
        if (active) setAvailable(Boolean(res.data?.available));
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  if (!available) return null;
  return (
    <Link
      href="/auth/forgot-password"
      className="text-xs text-muted-foreground underline-offset-4 hover:text-primary hover:underline"
    >
      Forgot password?
    </Link>
  );
}

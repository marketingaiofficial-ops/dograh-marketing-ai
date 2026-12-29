"use client";

import { DEFAULT_BRAND_NAME, useBrand, useBrandName } from "@/components/yvos/BrandingContext";
import { cn } from "@/lib/utils";

// YourVoiceOS brand lockup: the app icon plus the "YourVoiceOS" wordmark in the
// mono font, matching the original YourVoiceOS app. `mark` renders the icon only
// (collapsed sidebar). `inverse` is kept for callers that sit on an always-dark
// surface; the lockup reads on both themes, so it only forces light text.
// Height is controlled by the caller via className (e.g. "h-7").
// A white-labelled workspace or domain sees its own logo and name instead.
export function BrandLogo({
  className,
  inverse = false,
  mark = false,
}: {
  className?: string;
  inverse?: boolean;
  mark?: boolean;
}) {
  const { brand, ready } = useBrand();
  const name = useBrandName();
  const ours = name === DEFAULT_BRAND_NAME;
  const src = brand?.logo_url || (ours ? "/yourvoiceos-icon.png" : null);
  // eslint-disable-next-line @next/next/no-img-element
  const icon = src && <img src={src} alt={name} className={cn("w-auto shrink-0 select-none rounded-md object-contain", className, brand?.logo_url && "w-auto max-w-40", !ready && "invisible")} />;
  if (mark) {
    return icon;
  }
  return (
    <span className={cn("inline-flex items-center gap-2.5 font-mono font-medium", inverse && "text-white", !ready && "invisible")}>
      {icon}
      <span>{name}</span>
    </span>
  );
}

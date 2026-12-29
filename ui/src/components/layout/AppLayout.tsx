"use client";import { AlertTriangle, Menu, RefreshCw } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import React, { ReactNode } from "react";

import { NewUserOnboarding } from "@/components/onboarding/NewUserOnboarding";
import { Button } from "@/components/ui/button";
import { SidebarInset, SidebarProvider, useSidebar } from "@/components/ui/sidebar";
import { WorkspaceSetupGate } from "@/components/workspace/WorkspaceSetupGate";
import { BrandLinks, BrandMark } from "@/components/yvos/BrandingContext";
import { useAccess } from "@/context/AccessContext";
import { useAppConfig } from "@/context/AppConfigContext";
import { LeadFormsProvider } from "@/context/LeadFormsContext";
import { PUBLIC_PAGES } from "@/lib/publicPages";

import { AppSidebar } from "./AppSidebar";
import { NoWorkspace } from "./NoWorkspace";

function AppHeader() {
  const { toggleSidebar } = useSidebar();

  return (
    <header className="sticky top-[var(--event-banner-h,0px)] z-50 flex items-center justify-between border-b border-border/70 bg-background/85 px-4 py-2.5 backdrop-blur md:px-8">
      <div className="flex items-center gap-3">
        <Button variant="ghost" size="icon" onClick={toggleSidebar} aria-label="Open menu" className="md:hidden">
          <Menu className="h-5 w-5" />
        </Button>
        <Link href="/" className="font-mono text-sm font-medium tracking-[0.22em] text-foreground"><BrandMark /></Link>
      </div>
      <div className="hidden items-center gap-5 sm:flex">
        <BrandLinks />
        <span className="font-mono text-[11px] text-muted-foreground">
          voice AI workspace
        </span>
      </div>
    </header>
  );
}

function BackendStatusBanner() {
  const { config, loading, refresh } = useAppConfig();

  if (!config || config.backendStatus === "reachable") {
    return null;
  }

  const backendUrl = config.backendUrl && config.backendUrl !== "unknown"
    ? config.backendUrl
    : "the configured backend";
  const message = config.backendMessage || `Backend is not reachable at ${backendUrl}.`;

  return (
    <div
      role="alert"
      className="border-b border-amber-300 bg-amber-50 px-4 py-3 text-amber-950 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100"
    >
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex min-w-0 items-start gap-3">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" />
          <div className="min-w-0">
            <p className="text-sm font-semibold">Backend connection failed</p>
            <p className="break-words text-sm">{message}</p>
          </div>
        </div>
        <Button
          variant="outline"
          size="sm"
          onClick={() => void refresh()}
          disabled={loading}
          className="h-8 shrink-0 border-amber-400 bg-transparent text-amber-950 hover:bg-amber-100 dark:border-amber-700 dark:text-amber-100 dark:hover:bg-amber-900/40"
        >
          <RefreshCw className="h-4 w-4" />
          Retry
        </Button>
      </div>
    </div>
  );
}

interface AppLayoutProps {
  children: ReactNode;
}

const AppLayout: React.FC<AppLayoutProps> = ({ children }) => {
  const pathname = usePathname();

  // Check if current route should have sidebar
  // Hide sidebar for root (/), /handler routes (Stack Auth routes), and /auth routes
  const shouldShowSidebar = pathname !== "/" && !pathname.startsWith("/handler") && !pathname.startsWith("/auth") && !pathname.startsWith("/invite/") && !pathname.startsWith("/get-service-key") && pathname !== "/connect" && !pathname.startsWith("/workspace/setup") && !pathname.startsWith("/admin") && !PUBLIC_PAGES.includes(pathname);

  // Someone removed from their last workspace can sign in but has nothing to
  // open: every page would only show errors.
  const { access, ready } = useAccess();
  const needsWorkspace = pathname !== "/workspace" && pathname !== "/account-settings";
  const hasNoWorkspace = ready && access !== null && access.workspace === null;

  // Only match the exact editor page /workflow/<id>, not sub-routes like /workflow/<id>/runs
  const isWorkflowEditor = /^\/workflow\/\d+$/.test(pathname);

  // Always render SidebarProvider to keep the component tree shape consistent
  // across route changes (avoids React hooks ordering violations during navigation).
  // Start collapsed (icon rail) on each fresh load; expanding persists within the
  // session (the provider lives in the root layout) but resets on a hard reload.
  return (
    <SidebarProvider defaultOpen={false}>
      {shouldShowSidebar ? (
        <LeadFormsProvider>
          <NewUserOnboarding />
          <WorkspaceSetupGate />
          <div className="flex min-h-screen w-full">
            <AppSidebar />
            {/* min-w-0: wide tables scroll in their own box instead of pushing the page past the edge. */}
            <SidebarInset className="min-w-0 flex-1">
              <BackendStatusBanner />
              {!isWorkflowEditor && <AppHeader />}

              {/* Main content area */}
              <main className="app-surface flex-1">
                {hasNoWorkspace && needsWorkspace ? <NoWorkspace /> : children}
              </main>
            </SidebarInset>
          </div>
        </LeadFormsProvider>
      ) : (
        <div className="app-surface w-full flex-1">
          <BackendStatusBanner />
          {children}
        </div>
      )}
    </SidebarProvider>
  );
};

export default AppLayout;

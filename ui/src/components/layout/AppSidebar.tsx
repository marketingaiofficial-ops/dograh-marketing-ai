"use client";

import {
  AlertTriangle,
  ArrowUpCircle,
  AudioLines,
  Brain,
  CircleDollarSign,
  Database,
  FileText,
  Home,
  Key,
  LogOut,
  type LucideIcon,
  Megaphone,
  Palette,
  PanelLeft,
  Phone,
  Plug,
  ScrollText,
  Settings,
  ShieldCheck,
  TrendingUp,
  UserRound,
  Users,
  Workflow,
  Wrench,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import React from "react";

import { BrandLogo } from "@/components/BrandLogo";
import { LocalTeamSwitcher } from "@/components/layout/LocalTeamSwitcher";
import { SidebarTeamSwitcher } from "@/components/layout/SidebarTeamSwitcher";
import ThemeToggle from "@/components/ThemeSwitcher";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
  SidebarTrigger,
  useSidebar,
} from "@/components/ui/sidebar";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { AdminPanelMenuItem } from "@/components/yvos/admin/AdminPanelMenuItem";
import { useBrand } from "@/components/yvos/BrandingContext";
import { useAccess } from "@/context/AccessContext";
import { useAppConfig } from "@/context/AppConfigContext";
import { useTelephonyConfigWarnings } from "@/context/TelephonyConfigWarningsContext";
import { useLatestReleaseVersion } from "@/hooks/useLatestReleaseVersion";
import { Perm, type Permission } from "@/lib/access/permissions";
import { useAuth } from "@/lib/auth";
import { accountProfile } from "@/lib/auth/profile";
import { cn } from "@/lib/utils";

type SidebarNavItem = {
  title: string;
  url: string;
  icon: LucideIcon;
  showsTelephonyWarning?: boolean;
  /**
   * Workspace permission the page needs. Members without it do not see the
   * link. Configuration pages ask for the permission to change things: a
   * member who may only look gets nothing useful from a page of edit forms.
   */
  permission?: Permission;
  /** YourVoiceOS: only for workspaces that were given white label. */
  whiteLabelOnly?: boolean;
};

type SidebarNavSection = {
  label?: string;
  items: SidebarNavItem[];
};

const TELEPHONY_WARNING_COPY = "Action required";

const NAV_SECTIONS: SidebarNavSection[] = [
  {
    items: [
      {
        title: "Overview",
        url: "/overview",
        icon: Home,
      },
    ],
  },
  {
    label: "Build",
    items: [
      {
        title: "Agents",
        url: "/workflow",
        permission: Perm.WORKFLOWS_READ,
        icon: Workflow,
      },
      {
        title: "Providers",
        url: "/provider-connections",
        permission: Perm.CREDENTIALS_MANAGE,
        icon: Plug,
      },
      {
        title: "Models",
        url: "/model-configurations",
        permission: Perm.CREDENTIALS_MANAGE,
        icon: Brain,
      },
      {
        title: "Telephony",
        url: "/telephony-configurations",
        permission: Perm.TELEPHONY_MANAGE,
        icon: Phone,
        showsTelephonyWarning: true,
      },
      {
        title: "Tools",
        url: "/tools",
        permission: Perm.WORKFLOWS_READ,
        icon: Wrench,
      },
      {
        title: "Credentials",
        url: "/credentials",
        permission: Perm.CREDENTIALS_MANAGE,
        icon: ShieldCheck,
      },
      {
        title: "Files",
        url: "/files",
        permission: Perm.WORKFLOWS_READ,
        icon: Database,
      },
      {
        title: "Campaigns",
        url: "/campaigns",
        permission: Perm.CAMPAIGNS_READ,
        icon: Megaphone,
      },
      {
        title: "Recordings",
        url: "/recordings",
        permission: Perm.WORKFLOWS_READ,
        icon: AudioLines,
      },
      {
        title: "Developers",
        url: "/api-keys",
        permission: Perm.API_KEYS_MANAGE,
        icon: Key,
      },
    ],
  },
  {
    label: "Manage",
    items: [
      {
        title: "Call logs",
        url: "/usage",
        permission: Perm.CALLS_READ,
        icon: TrendingUp,
      },
      {
        title: "Billing",
        url: "/billing",
        permission: Perm.BILLING_READ,
        icon: CircleDollarSign,
      },
      {
        title: "Analytics",
        url: "/analytics",
        permission: Perm.CALLS_READ,
        icon: FileText,
      },
      {
        title: "Audit logs",
        url: "/audit-logs",
        permission: Perm.ORG_MANAGE,
        icon: ScrollText,
      },
      {
        title: "White label",
        url: "/white-label",
        permission: Perm.ORG_MANAGE,
        icon: Palette,
        whiteLabelOnly: true,
      },
      {
        title: "Workspace",
        url: "/workspace",
        icon: Users,
      },
    ],
  },
];

export function AppSidebar() {
  const pathname = usePathname();
  const { state, isMobile, setOpenMobile } = useSidebar();
  const { provider, logout, user } = useAuth();
  const { can } = useAccess();
  const { brand } = useBrand();
  const { config } = useAppConfig();
  const {
    telnyxMissingWebhookPublicKeyCount,
    vonageMissingSignatureSecretCount,
  } = useTelephonyConfigWarnings();
  const hasTelephonyWarning =
    telnyxMissingWebhookPublicKeyCount > 0 ||
    vonageMissingSignatureSecretCount > 0;
  const isCollapsed = !isMobile && state === "collapsed";

  // Version info from app config context
  const versionInfo = config ? { ui: config.uiVersion, api: config.apiVersion } : null;

  // Check for updates only on self-hosted (OSS) deployments — cloud is managed for the user.
  // YourVoiceOS: no upstream "Update" / "Latest" badges in the sidebar.
  const { latest: latestRelease, isBehind, isLatest } = useLatestReleaseVersion(
    versionInfo?.ui,
    { enabled: false },
  );

  const isActive = (path: string) => pathname.startsWith(path);

  const navSections = NAV_SECTIONS.map((section) => ({
    ...section,
    items: section.items.filter((item) => (!item.permission || can(item.permission)) && (!item.whiteLabelOnly || !!brand?.white_label_enabled)),
  })).filter((section) => section.items.length > 0);

  const handleMobileNavClick = () => {
    if (isMobile) {
      setOpenMobile(false);
    }
  };

  const SidebarLink = ({ item }: { item: SidebarNavItem }) => {
    const isItemActive = isActive(item.url);
    const Icon = item.icon;
    const showWarningDot = item.showsTelephonyWarning && hasTelephonyWarning;
    const tooltip = {
      children: (
        <div className="notranslate" translate="no">
          <p>{item.title}</p>
          {showWarningDot && (
            <p className="text-amber-600 dark:text-amber-400">{TELEPHONY_WARNING_COPY}</p>
          )}
        </div>
      ),
    };
    const warningIndicator = (
      <AlertTriangle
        aria-label="Action required on a telephony configuration"
        className={cn(
          "text-amber-500",
          isCollapsed ? "absolute -right-0.5 -top-0.5 h-3 w-3" : "ml-auto h-3.5 w-3.5"
        )}
      />
    );

    return (
      <SidebarMenuButton
        asChild
        tooltip={tooltip}
        className={cn(
          "rounded-md text-sidebar-foreground/70 transition-colors hover:bg-sidebar-accent hover:text-sidebar-foreground",
          isItemActive &&
            "bg-sidebar-accent text-sidebar-foreground hover:bg-sidebar-accent"
        )}
      >
        <Link
          href={item.url}
          onClick={handleMobileNavClick}
          className={cn("relative", isCollapsed && "justify-center")}
          translate="no"
        >
          <Icon className="h-4 w-4 shrink-0" />
          <span
            className={cn("notranslate min-w-0 flex-1 truncate", isCollapsed && "sr-only")}
            translate="no"
          >
            {item.title}
          </span>
          {showWarningDot && (
            isCollapsed ? (
              warningIndicator
            ) : (
              <Tooltip>
                <TooltipTrigger asChild>
                  {warningIndicator}
                </TooltipTrigger>
                <TooltipContent side="right">
                  <p>{TELEPHONY_WARNING_COPY}</p>
                </TooltipContent>
              </Tooltip>
            )
          )}
        </Link>
      </SidebarMenuButton>
    );
  };

  // Footer identity trigger: avatar initials only (no name), in a subtle
  // bordered circle. Same treatment expanded and collapsed.
  const { name, email } = accountProfile(user);
  const displayIdentity = name || email || "";
  const userInitials =
    displayIdentity
      .split(/[\s@]/)
      .filter(Boolean)
      .slice(0, 2)
      .map((s: string) => s[0]?.toUpperCase())
      .join("") || "U";

  const userChipTrigger = (
    <Button
      variant="ghost"
      size="icon"
      aria-label="Account menu"
      className="h-7 w-7 shrink-0 cursor-pointer rounded-full border border-border/80 bg-muted/40 hover:bg-muted/60"
    >
      <span className="text-xs font-medium">{userInitials}</span>
    </Button>
  );

  // YourVoiceOS: no upstream "Hire an Expert" upsell in the sidebar footer.
  const hireExpertButton = null;

  return (
    <Sidebar collapsible="icon" variant="sidebar" className="border-r border-sidebar-border">
      <SidebarHeader className="px-2 py-3 notranslate" translate="no">
        <div className="flex items-center justify-between">
          <div className={cn("flex items-center gap-2", isCollapsed && "hidden")}>
            <Link
              href="/"
              className="notranslate flex items-center gap-2 px-1"
              translate="no"
            >
              <BrandLogo className="h-6 w-6" />
            </Link>
            {isBehind && latestRelease && (
              <Tooltip>
                <TooltipTrigger asChild>
                  <a
                    href="/help"
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 rounded-md border bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium leading-none text-amber-900 transition-opacity hover:opacity-80 dark:bg-amber-950 dark:text-amber-200"
                  >
                    <ArrowUpCircle className="h-3 w-3" />
                    Update
                  </a>
                </TooltipTrigger>
                <TooltipContent side="bottom">
                  <p>Latest: {latestRelease} - click to see the update guide</p>
                </TooltipContent>
              </Tooltip>
            )}
            {isLatest && (
              <Tooltip>
                <TooltipTrigger asChild>
                  <span className="inline-flex items-center rounded-md border bg-emerald-50 px-1.5 py-0.5 text-[10px] font-medium leading-none text-emerald-900 dark:bg-emerald-950 dark:text-emerald-200">
                    Latest
                  </span>
                </TooltipTrigger>
                <TooltipContent side="bottom">
                  <p>You&apos;re running the latest release</p>
                </TooltipContent>
              </Tooltip>
            )}
          </div>

          <SidebarTrigger className={cn("hover:bg-accent", isCollapsed && "mx-auto")}>
            <PanelLeft className="h-4 w-4" />
          </SidebarTrigger>
        </div>

        {/* YourVoiceOS: self-hosted installs keep the YourVoiceOS team chip
            (LocalTeamSwitcher, below) instead of Dograh's workspace switcher. */}
        {provider === "stack" && (
          <div className="mt-3 notranslate" translate="no">
            <SidebarTeamSwitcher />
          </div>
        )}

        {provider !== "stack" && (
          <div className={cn("mt-3 notranslate", isCollapsed && "hidden")} translate="no">
            <LocalTeamSwitcher />
          </div>
        )}
      </SidebarHeader>

      <SidebarContent className={cn("notranslate", isCollapsed && "px-0")} translate="no">
        {navSections.map((section, index) => (
          <SidebarGroup
            key={section.label ?? "overview"}
            className={index === 0 ? "mt-2" : "mt-3"}
          >
            {section.label && (
              <SidebarGroupLabel
                className={cn(
                  "notranslate font-mono text-[0.68rem] font-normal uppercase tracking-[0.08em] text-muted-foreground",
                  isCollapsed && "hidden"
                )}
                translate="no"
              >
                {section.label}
              </SidebarGroupLabel>
            )}
            <SidebarMenu>
              {section.items.map((item) => (
                <SidebarMenuItem key={item.title}>
                  <SidebarLink item={item} />
                </SidebarMenuItem>
              ))}
            </SidebarMenu>
          </SidebarGroup>
        ))}
      </SidebarContent>

      <SidebarFooter
        className={cn("border-t border-sidebar-border p-3 notranslate", isCollapsed && "p-2")}
        translate="no"
      >
        <div className="space-y-2">
          <div
            className={cn(
              "flex items-center justify-between gap-1",
              isCollapsed && "flex-col"
            )}
          >
            {/* The mobile sidebar already owns the modal focus and pointer lock. */}
            <DropdownMenu modal={!isMobile}>
              <DropdownMenuTrigger asChild>
                {userChipTrigger}
              </DropdownMenuTrigger>
              <DropdownMenuContent side="top" align="start" className="w-56" inline={isMobile}>
                <DropdownMenuLabel className="font-normal">
                  <div className="flex flex-col space-y-1">
                    {name && (
                      <p className="text-sm font-medium">{name}</p>
                    )}
                    {email && (
                      <p className="text-xs text-muted-foreground">{email}</p>
                    )}
                  </div>
                </DropdownMenuLabel>
                <DropdownMenuSeparator />
                <DropdownMenuItem asChild className="cursor-pointer">
                  <Link href="/account-settings" onClick={handleMobileNavClick}>
                    <UserRound className="mr-2 h-4 w-4" />
                    Account Settings
                  </Link>
                </DropdownMenuItem>
                <DropdownMenuItem asChild className="cursor-pointer">
                  <Link href="/settings" onClick={handleMobileNavClick}>
                    <Settings className="mr-2 h-4 w-4" />
                    Platform Settings
                  </Link>
                </DropdownMenuItem>
                <DropdownMenuItem onClick={() => logout()} className="cursor-pointer">
                  <LogOut className="mr-2 h-4 w-4" />
                  Sign out
                </DropdownMenuItem>
                <AdminPanelMenuItem onClick={handleMobileNavClick} />
              </DropdownMenuContent>
            </DropdownMenu>
            {hireExpertButton}
          </div>

          <div className="mt-1 flex justify-center">
            <Tooltip>
              <TooltipTrigger asChild>
                <div className="notranslate" translate="no">
                  <ThemeToggle
                    showLabel={false}
                    className="rounded-full hover:bg-accent hover:text-accent-foreground"
                  />
                </div>
              </TooltipTrigger>
              <TooltipContent side={isCollapsed ? "right" : "top"}>
                <p>Toggle theme</p>
              </TooltipContent>
            </Tooltip>
          </div>
        </div>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  );
}

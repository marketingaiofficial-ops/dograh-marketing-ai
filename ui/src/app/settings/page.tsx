"use client";

import { ExternalLink } from "lucide-react";

import { CallEventsSection } from "@/components/CallEventsSection";
import { PageLayout } from "@/components/layout/PageLayout";
import { MCPSection } from "@/components/MCPSection";
import { OrganizationPreferencesSection } from "@/components/OrganizationPreferencesSection";
import { TelemetrySection } from "@/components/TelemetrySection";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { WorkspaceProfileSection } from "@/components/workspace/WorkspaceProfileSection";
import { BrandingSection } from "@/components/yvos/BrandingSection";
import { EraseWorkspaceSection } from "@/components/yvos/EraseWorkspaceSection";
import { WebhookSigningSection } from "@/components/yvos/WebhookSigningSection";
import { LicenseSection } from "@/ee";

export default function SettingsPage() {
  return (
    <PageLayout eyebrow="workspace" title="Settings" description="Manage your platform configuration and integrations." width="narrow">

      <Card>
        <CardHeader>
          <CardTitle>Workspace</CardTitle>
          <CardDescription>
            Your workspace name and who it is for.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <WorkspaceProfileSection />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Preferences</CardTitle>
          <CardDescription>
            Set organization-wide defaults such as the test phone number and
            timezone.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <OrganizationPreferencesSection />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>MCP Server</CardTitle>
          <CardDescription>
            Let AI agents access your YourVoiceOS workspace and documentation via
            the Model Context Protocol.{" "}
            <a
              href="https://docs.dograh.com/integrations/mcp"
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-0.5 underline"
            >
              Learn more <ExternalLink className="h-3 w-3" />
            </a>
          </CardDescription>
        </CardHeader>
        <CardContent>
          <MCPSection />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Telemetry</CardTitle>
          <CardDescription>
            Configure Langfuse tracing for your voice agent calls.{" "}
            <a
              href="https://docs.dograh.com/configurations/tracing"
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-0.5 underline"
            >
              Learn more <ExternalLink className="h-3 w-3" />
            </a>
          </CardDescription>
        </CardHeader>
        <CardContent>
          <TelemetrySection />
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Call events</CardTitle>
          <CardDescription>Configure where your organization sends call diagnostics.</CardDescription>
        </CardHeader>
        <CardContent>
          <CallEventsSection />
        </CardContent>
      </Card>
      {/* YourVoiceOS (fork add-on): white-label, signed webhooks, data erase. */}
      <Card>
        <CardHeader>
          <CardTitle>Branding</CardTitle>
          <CardDescription>Your own name, logo, colour and domain for this workspace.</CardDescription>
        </CardHeader>
        <CardContent>
          <BrandingSection />
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Webhook signing</CardTitle>
          <CardDescription>Sign every webhook so receivers can prove it came from this workspace.</CardDescription>
        </CardHeader>
        <CardContent>
          <WebhookSigningSection />
        </CardContent>
      </Card>
      <LicenseSection />
      <Card className="border-destructive/40">
        <CardHeader>
          <CardTitle>Erase workspace data</CardTitle>
          <CardDescription>Permanently delete everything in this workspace.</CardDescription>
        </CardHeader>
        <CardContent>
          <EraseWorkspaceSection />
        </CardContent>
      </Card>
    </PageLayout>
  );
}

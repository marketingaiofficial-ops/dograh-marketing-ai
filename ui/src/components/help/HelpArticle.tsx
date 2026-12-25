"use client";

import "./help-article.css";

import { useMemo } from "react";

import { useAppConfig } from "@/context/AppConfigContext";
import { withApiAddress } from "@/help/apiAddress";
import { resolveBrowserBackendUrl } from "@/lib/apiClient";

/** One guide. The HTML is generated from our own docs folder, never from users. */
export function HelpArticle({ html }: { html: string }) {
    const { config } = useAppConfig();
    const content = useMemo(
        () => withApiAddress(html, config ? resolveBrowserBackendUrl(config.backendApiEndpoint) : ""),
        [html, config],
    );
    return <article className="help-article" dangerouslySetInnerHTML={{ __html: content }} />;
}

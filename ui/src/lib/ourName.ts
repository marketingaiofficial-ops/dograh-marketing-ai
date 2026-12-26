/**
 * Backend text that names Dograh, shown with the name people here know. The
 * hosted sites it mentions become this dashboard's own Help and Billing pages.
 */
export function withOurName(text: string): string {
    return text
        .replace(/https:\/\/docs\.dograh\.com[\w/#-]*/g, ourGuideUrl)
        .replace(/sign up on app\.dograh\.com to create a new service key and set up in/, "add credits on the Billing page or choose other models in")
        .replace(/at app\.dograh\.com(?!\/)/g, "on the Billing page")
        .replace(/\bDograh\b/g, "YourVoiceOS");
}

/** Guide addresses the backend still sends, opened in the dashboard's own Help. */
export function ourGuideUrl(url: string): string {
    return url
        .replace(/^https:\/\/docs\.dograh\.com(?=\/|$)/, "/help")
        .replace("/help/integrations/telephony/dograh-sip", "/help/integrations/telephony/sip");
}

/** Rename every text in backend metadata, such as node and provider settings. */
export function metadataWithOurName<T>(metadata: T): T {
    return JSON.parse(JSON.stringify(metadata, (_key, value) => typeof value === "string" ? withOurName(value) : value));
}

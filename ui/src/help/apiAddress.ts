/** Put this installation's own API address into a guide's examples. */
export function withApiAddress(html: string, backendUrl: string): string {
    const base = backendUrl.replace(/\/+$/, "") || "https://your-domain";
    return html
        .replaceAll("https://__API_HOST__", base)
        .replaceAll("wss://__API_HOST__", base.replace(/^http/, "ws"))
        .replaceAll("__API_HOST__", base.replace(/^https?:\/\//, ""));
}

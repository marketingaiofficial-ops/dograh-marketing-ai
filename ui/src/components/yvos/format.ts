/**
 * YourVoiceOS (fork add-on): shared helpers for the billing and admin
 * screens. Amounts travel from the API in paise (1 rupee = 100 paise).
 */

export function rupees(paise: number | null | undefined): string {
    const value = (paise ?? 0) / 100;
    return value.toLocaleString('en-IN', {
        style: 'currency',
        currency: 'INR',
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
    });
}

export function perMinute(paise: number | null | undefined): string {
    return `${rupees(paise)}/min`;
}

export function minutesFromSeconds(seconds: number | null | undefined): string {
    const total = Math.max(0, seconds ?? 0);
    const m = Math.floor(total / 60);
    const s = total % 60;
    return s ? `${m} min ${s} s` : `${m} min`;
}

/** Opens an HTML document (an invoice) the API returned, in a new tab. */
export function openHtmlInNewTab(html: string): void {
    const blob = new Blob([html], { type: 'text/html' });
    const url = URL.createObjectURL(blob);
    const win = window.open(url, '_blank', 'noopener');
    if (!win) {
        // Pop-up blocked: fall back to the same tab.
        window.location.href = url;
    }
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export const KIND_LABELS: Record<string, string> = {
    topup: 'Top-up',
    call: 'Call',
    adjustment: 'Adjustment',
    trial: 'Opening credit',
};

/** "Phone call · inbound", "Web call", "Text chat". */
export function callTypeLabel(mode: string | null | undefined, direction?: string | null): string {
    if (!mode) return '-';
    if (mode === 'textchat') return 'Text chat';
    if (mode === 'webrtc' || mode === 'smallwebrtc') return 'Web call';
    return direction === 'inbound' || direction === 'outbound' ? `Phone call · ${direction}` : 'Phone call';
}

/** Saves a downloaded file under this name. */
export function saveBlob(blob: Blob, filename: string): void {
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
}

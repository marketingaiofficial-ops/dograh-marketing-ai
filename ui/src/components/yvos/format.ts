/**
 * YourVoiceOS (fork add-on): shared helpers for the billing, branding and
 * data screens. Amounts travel from the API in paise (1 rupee = 100 paise).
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

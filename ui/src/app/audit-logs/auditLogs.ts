// YourVoiceOS audit log (fork, add-only): helpers for the /audit-logs page.
import { exportAuditLogsApiV1AuditLogsExportCsvGet } from '@/client/sdk.gen';
import type { ListAuditLogsApiV1AuditLogsGetData } from '@/client/types.gen';
import { detailFromError } from '@/lib/apiError';

export type AuditQuery = Omit<ListAuditLogsApiV1AuditLogsGetData['query'], 'page' | 'page_size'>;

/** Today's date (YYYY-MM-DD) as seen in ``timezone``, moved by ``days``. */
export function dayIn(timezone: string, days = 0, now = new Date()): string {
    const today = new Intl.DateTimeFormat('en-CA', {
        timeZone: timezone,
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
    }).format(now);
    const date = new Date(`${today}T00:00:00Z`);
    date.setUTCDate(date.getUTCDate() + days);
    return date.toISOString().slice(0, 10);
}

/** "Dec 26, 2026" and "at 7:58 AM GMT+5:30", as in GoHighLevel's list. */
export function dateParts(value: string, timezone: string): { date: string; time: string } {
    const at = new Date(value);
    return {
        date: at.toLocaleDateString('en-US', { timeZone: timezone, month: 'short', day: 'numeric', year: 'numeric' }),
        time: `at ${at.toLocaleTimeString('en-IN', {
            timeZone: timezone,
            hour: 'numeric',
            minute: '2-digit',
            hour12: true,
            timeZoneName: 'short',
        }).replace(/\b(am|pm)\b/, (m) => m.toUpperCase())}`,
    };
}

const AVATARS = [
    'bg-teal-200 text-teal-900',
    'bg-fuchsia-200 text-fuchsia-900',
    'bg-rose-200 text-rose-900',
    'bg-sky-200 text-sky-900',
    'bg-violet-200 text-violet-900',
    'bg-amber-200 text-amber-900',
];

/** The same person always gets the same color. */
export function avatarClass(name: string): string {
    let sum = 0;
    for (const char of name) sum = (sum * 31 + char.charCodeAt(0)) % 997;
    return AVATARS[sum % AVATARS.length];
}

export async function downloadAuditCsv(query: AuditQuery): Promise<void> {
    const response = await exportAuditLogsApiV1AuditLogsExportCsvGet({ query, parseAs: 'blob' });
    if (response.error || !response.data) {
        throw new Error(detailFromError(response.error, 'Could not export the audit log.'));
    }
    const url = URL.createObjectURL(response.data as unknown as Blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `audit-logs-${query.start}-to-${query.end}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
}

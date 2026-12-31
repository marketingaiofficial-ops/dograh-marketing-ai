// YourVoiceOS (fork add-on): the platform's own address and addresses beside it.

import { client } from '@/client/client.gen';

/** The platform's own address, also when the page is open on a custom domain. */
export function dashboardHost(): string {
    try {
        return new URL(client.getConfig().baseUrl || window.location.origin, window.location.origin).hostname;
    } catch {
        return window.location.hostname;
    }
}

/** Is this an address we hand out ourselves: acme.ours.com beside voice.ours.com?
 * Then the customer has no record to add. */
export function isOurSubdomain(domain: string, host: string): boolean {
    const parent = host.split('.').slice(1).join('.');
    return parent.includes('.') && domain.toLowerCase().endsWith(`.${parent.toLowerCase()}`);
}

/** Is the page open on a white-label customer's address? The platform's own
 * admin panel is not offered there. */
export function onCustomerAddress(): boolean {
    const here = window.location.hostname;
    return here !== 'localhost' && here !== '127.0.0.1' && here !== dashboardHost();
}

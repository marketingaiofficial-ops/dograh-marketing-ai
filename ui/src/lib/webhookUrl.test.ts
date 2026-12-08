import { afterEach, expect, it, vi } from 'vitest';

import { isLocalOrPrivateUrl, resolveWebhookBaseUrl } from './webhookUrl';

afterEach(() => vi.unstubAllEnvs());

it('classifies local, private and public addresses', () => {
    for (const url of ['http://localhost:8000', 'http://127.0.0.1:8000', 'http://10.0.0.5', 'http://192.168.1.2:8000', 'http://172.20.0.3', 'http://100.64.1.1', 'http://[::1]:8000']) {
        expect(isLocalOrPrivateUrl(url)).toBe(true);
    }
    for (const url of ['https://voice.example.com', 'http://203.0.113.10:8000', 'https://abc.trycloudflare.com']) {
        expect(isLocalOrPrivateUrl(url)).toBe(false);
    }
});

it('keeps the existing order: tunnel URL first, then origin', () => {
    vi.stubEnv('NEXT_PUBLIC_BACKEND_URL', '');
    expect(resolveWebhookBaseUrl('https://abc.trycloudflare.com', 'https://voice.example.com')).toBe('https://abc.trycloudflare.com');
    expect(resolveWebhookBaseUrl(null, 'http://localhost:8000')).toBe(window.location.origin);
    expect(resolveWebhookBaseUrl()).toBe(window.location.origin);
});

it('uses a public backend endpoint (fixed domain) when there is no tunnel URL', () => {
    vi.stubEnv('NEXT_PUBLIC_BACKEND_URL', '');
    expect(resolveWebhookBaseUrl(null, 'https://voice.example.com/')).toBe('https://voice.example.com');
});

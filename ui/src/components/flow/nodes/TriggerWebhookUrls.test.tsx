import { render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';

vi.mock('@xyflow/react', () => ({ NodeToolbar: () => null, Position: { Right: 'right' } }));
vi.mock('@/context/AppConfigContext', () => ({ useAppConfig: () => ({ config: {} }) }));

import { buildTriggerEndpoints, GhlUrlPanel, TriggerWebhookUrls } from './GenericNode';

const base = 'https://example.trycloudflare.com';

it('builds the existing and GoHighLevel trigger URLs', () => {
    expect(buildTriggerEndpoints('abc', base)).toEqual({
        production: `${base}/api/v1/public/agent/abc`,
        test: `${base}/api/v1/public/agent/test/abc`,
        ghlProduction: `${base}/api/v1/public/agent/ghl/abc`,
        ghlTest: `${base}/api/v1/public/agent/ghl/test/abc`,
    });
    expect(buildTriggerEndpoints(undefined, base)).toEqual({
        production: '', test: '', ghlProduction: '', ghlTest: '',
    });
});

it('keeps the Test URL tab as default and adds a GoHighLevel tab', () => {
    render(<TriggerWebhookUrls endpoints={buildTriggerEndpoints('abc', base)} />);
    expect(screen.getByRole('tab', { name: 'GoHighLevel URL' })).toBeTruthy();
    expect(screen.getByRole('tab', { name: 'Test URL' }).getAttribute('data-state')).toBe('active');
    expect(screen.getAllByText(`${base}/api/v1/public/agent/test/abc`).length).toBeGreaterThan(0);
});

it('shows both GoHighLevel URLs with setup steps', () => {
    render(<GhlUrlPanel endpoints={buildTriggerEndpoints('abc', base)} />);
    expect(screen.getByText(`${base}/api/v1/public/agent/ghl/test/abc`)).toBeTruthy();
    expect(screen.getByText(`${base}/api/v1/public/agent/ghl/abc`)).toBeTruthy();
    expect(screen.getByText('X-API-Key')).toBeTruthy();
});

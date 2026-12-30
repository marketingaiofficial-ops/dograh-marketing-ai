import { describe, expect, it } from 'vitest';

import { isOurSubdomain } from './ourDomain';

describe('addresses on our own domain', () => {
    it.each([
        ['cherry.ours.com', 'voice.ours.com', true],
        ['Cherry.Ours.com', 'voice.ours.com', true],
        ['app.acme.in', 'voice.ours.com', false],
        ['app.notours.com', 'voice.ours.com', false],
        ['app.acme.com', 'ours.com', false],
        ['app.acme.in', 'localhost', false],
        ['app.acme.in', '', false],
    ])('%s beside %s: %s', (domain, host, expected) => {
        expect(isOurSubdomain(domain, host)).toBe(expected);
    });
});

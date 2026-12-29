import { describe, expect, it } from 'vitest';

import { brandColorCss } from './brandColor';

const primary = (css: string, theme: 'light' | 'dark') => {
    const block = theme === 'dark' ? css.split('html:root.dark{')[1] : css.split('html:root.dark{')[0];
    return /--primary:(#[0-9a-f]{6})/.exec(block)![1];
};

describe('brand colour', () => {
    it('ignores anything that is not a plain colour', () => {
        for (const bad of [null, undefined, '', 'red', '#12', '#12345g', '#fff;}body{display:none']) {
            expect(brandColorCss(bad)).toBeNull();
        }
    });

    it('keeps a colour that is already readable', () => {
        expect(primary(brandColorCss('#1a5fb4')!, 'light')).toBe('#1a5fb4');
        expect(primary(brandColorCss('#ffb74d')!, 'dark')).toBe('#ffb74d');
    });

    it('lightens a dark colour on dark pages and darkens a light one on light pages', () => {
        expect(primary(brandColorCss('#000000')!, 'dark')).not.toBe('#000000');
        expect(primary(brandColorCss('#000000')!, 'light')).toBe('#000000');
        expect(primary(brandColorCss('#ffff00')!, 'light')).not.toBe('#ffff00');
        expect(primary(brandColorCss('#ffff00')!, 'dark')).toBe('#ffff00');
    });

    it('puts readable text on the buttons', () => {
        expect(brandColorCss('#ffff00')!.split('html:root.dark{')[1]).toContain('--primary-foreground:#111111');
        expect(brandColorCss('#1a3f7a')!.split('html:root.dark{')[0]).toContain('--primary-foreground:#ffffff');
    });
});

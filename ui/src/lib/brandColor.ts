/**
 * YourVoiceOS (fork add-on): turns a customer's brand colour into dashboard
 * colours that stay readable. The same colour is used for buttons and for
 * link text, so it is made lighter on dark pages and darker on light ones
 * until it can be read there.
 */

type Rgb = [number, number, number];

const LIGHT_PAGE: Rgb = [250, 251, 252];
const DARK_PAGE: Rgb = [24, 27, 31];
const READABLE = 4.5;

function parse(hex: string): Rgb | null {
    const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex.trim());
    return m ? [parseInt(m[1], 16), parseInt(m[2], 16), parseInt(m[3], 16)] : null;
}

function luminance(rgb: Rgb): number {
    const [r, g, b] = rgb.map((v) => {
        const c = v / 255;
        return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: Rgb, b: Rgb): number {
    const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
    return (hi + 0.05) / (lo + 0.05);
}

const toHex = (rgb: Rgb) => `#${rgb.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')}`;

function readableOn(color: Rgb, page: Rgb): Rgb {
    const target = luminance(page) > 0.5 ? 0 : 255;
    let out = color;
    for (let mix = 0; mix <= 1 && contrast(out, page) < READABLE; mix += 0.05) {
        out = color.map((v) => v + (target - v) * mix) as Rgb;
    }
    return out;
}

function rules(color: Rgb): string {
    const text = contrast(color, [255, 255, 255]) >= contrast(color, [17, 17, 17]) ? '#ffffff' : '#111111';
    const hex = toHex(color);
    return [
        ...['primary', 'cta', 'sidebar-primary'].flatMap((n) => [`--${n}:${hex}`, `--${n}-foreground:${text}`]),
        ...['ring', 'sidebar-ring'].map((n) => `--${n}:${hex}99`),
    ].join(';');
}

/** CSS for both themes, or null when the colour is not a #RRGGBB value. */
export function brandColorCss(hex: string | null | undefined): string | null {
    const color = hex ? parse(hex) : null;
    if (!color) return null;
    return `html:root{${rules(readableOn(color, LIGHT_PAGE))}}html:root.dark{${rules(readableOn(color, DARK_PAGE))}}`;
}

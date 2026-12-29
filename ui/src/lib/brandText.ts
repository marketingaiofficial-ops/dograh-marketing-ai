/**
 * YourVoiceOS (fork add-on): shows a white-label customer's own name wherever
 * the dashboard's texts say "YourVoiceOS", also in texts added later.
 *
 * Only what is shown changes. Code samples, things people type, technical
 * names such as the X-YourVoiceOS-Signature header, and anything inside a
 * `data-keep-name` element stay as they are.
 */

const OURS = 'YourVoiceOS';
// No lookbehind: older Safari cannot read it.
const NAME = /(^|[^\w./@-])YourVoiceOS(?![\w/@-]|\.\w)/g;
const ATTRIBUTES = ['title', 'placeholder', 'aria-label', 'alt'];
const KEEP = '[data-keep-name],[contenteditable="true"],code,pre,script,style,textarea,.monaco-editor';
/** The platform's own pages, which speak for the platform itself. */
const OWN_PAGES = /^\/(admin|superadmin|privacy|terms|pricing)(\/|$)/;

const REMEMBERED = 'yvos-brand-name';

/**
 * The brand is known now: ends EARLY_TITLE_SCRIPT, puts the title right when
 * it used an old name, and remembers the name for the next page load.
 */
export function rememberBrandName(name: string | null): void {
    window.dispatchEvent(new Event('yvos-brand-known'));
    try {
        const last = localStorage.getItem(REMEMBERED);
        if (last && last !== name && document.title.includes(last)) document.title = document.title.replaceAll(last, OURS);
        if (name) localStorage.setItem(REMEMBERED, name);
        else localStorage.removeItem(REMEMBERED);
    } catch { /* storage switched off: the tab shows our name for a moment */ }
}

/**
 * Runs before the page is drawn, so the browser tab never shows our name first.
 * The provider takes over once it knows the brand.
 */
export const EARLY_TITLE_SCRIPT = `(function(){try{
var n=localStorage.getItem('${REMEMBERED}');
if(!n||n.indexOf('${OURS}')>=0||${OWN_PAGES}.test(location.pathname))return;
var f=function(){if(document.title.indexOf('${OURS}')>=0)document.title=document.title.split('${OURS}').join(n)};
var o=new MutationObserver(f);f();
o.observe(document.head||document.documentElement,{childList:true,subtree:true,characterData:true});
window.addEventListener('yvos-brand-known',function(){o.disconnect()},{once:true});
}catch(e){}})();`;

export const isOwnPage = (path: string) => OWN_PAGES.test(path);

export function withBrandName(text: string, name: string): string {
    return text.replace(NAME, (_match, before: string) => before + name);
}

/** Keeps `root` in the brand's name until the returned function is called. */
export function brandTexts(root: HTMLElement, name: string): () => void {
    const texts = new Map<Text, { before: string; after: string }>();
    const attributes = new Map<Element, Record<string, { before: string; after: string }>>();

    const doText = (node: Text) => {
        const before = node.nodeValue ?? '';
        if (!before.includes(OURS) || node.parentElement?.closest(KEEP)) return;
        const after = withBrandName(before, name);
        if (after === before) return;
        texts.set(node, { before, after });
        node.nodeValue = after;
    };
    const doAttributes = (el: Element) => {
        for (const key of ATTRIBUTES) {
            const before = el.getAttribute(key);
            if (!before?.includes(OURS) || el.closest('[data-keep-name]')) continue;
            const after = withBrandName(before, name);
            if (after === before) continue;
            attributes.set(el, { ...attributes.get(el), [key]: { before, after } });
            el.setAttribute(key, after);
        }
    };
    const walk = (node: Node) => {
        if (node instanceof Text) return doText(node);
        if (!(node instanceof Element)) return;
        doAttributes(node);
        const walker = document.createTreeWalker(node, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
        while (walker.nextNode()) {
            const current = walker.currentNode;
            if (current instanceof Text) doText(current);
            else doAttributes(current as Element);
        }
    };

    const watch = new MutationObserver((changes) => {
        for (const change of changes) {
            if (change.type === 'childList') {
                change.addedNodes.forEach(walk);
                change.removedNodes.forEach(forget);
            } else if (change.type === 'characterData') doText(change.target as Text);
            else doAttributes(change.target as Element);
        }
    });
    const forget = (node: Node) => {
        if (node.isConnected) return;
        for (const text of texts.keys()) if (node.contains(text)) texts.delete(text);
        for (const el of attributes.keys()) if (node.contains(el)) attributes.delete(el);
    };

    walk(root);
    watch.observe(root, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRIBUTES });

    return () => {
        watch.disconnect();
        for (const [node, { before, after }] of texts) if (node.nodeValue === after) node.nodeValue = before;
        for (const [el, changed] of attributes) {
            for (const [key, { before, after }] of Object.entries(changed)) {
                if (el.getAttribute(key) === after) el.setAttribute(key, before);
            }
        }
    };
}

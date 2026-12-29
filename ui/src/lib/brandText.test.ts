import { afterEach, describe, expect, it } from "vitest";

import { brandTexts, EARLY_TITLE_SCRIPT, isOwnPage, rememberBrandName, withBrandName } from "./brandText";

const tick = () => new Promise((done) => setTimeout(done, 0));

describe("withBrandName", () => {
    it("renames our name in sentences", () => {
        expect(withBrandName("Welcome to YourVoiceOS. YourVoiceOS's agents (YourVoiceOS)", "Acme $& Co")).toBe("Welcome to Acme $& Co. Acme $& Co's agents (Acme $& Co)");
    });

    it("leaves technical names alone", () => {
        for (const text of ["X-YourVoiceOS-Signature", "window.YourVoiceOSWidget", "https://YourVoiceOS.com", "a/YourVoiceOS/b"]) {
            expect(withBrandName(text, "Acme")).toBe(text);
        }
    });

    it("knows the platform's own pages", () => {
        expect(["/admin", "/admin/customers", "/terms"].every(isOwnPage)).toBe(true);
        expect(["/", "/administrators", "/settings"].some(isOwnPage)).toBe(false);
    });
});

describe("the tab title from the first moment", () => {
    it("uses the remembered name, and rights itself when the brand changed", async () => {
        localStorage.clear();
        document.title = "Calls · YourVoiceOS";
        new Function(EARLY_TITLE_SCRIPT)();
        expect(document.title).toBe("Calls · YourVoiceOS");

        rememberBrandName("Acme");
        new Function(EARLY_TITLE_SCRIPT)();
        expect(document.title).toBe("Calls · Acme");
        document.title = "Tools · YourVoiceOS";
        await tick();
        expect(document.title).toBe("Tools · Acme");

        rememberBrandName(null);
        expect(document.title).toBe("Tools · YourVoiceOS");
        await tick();
        expect(document.title).toBe("Tools · YourVoiceOS");
        expect(localStorage.length).toBe(0);
    });
});

describe("brandTexts", () => {
    let stop = () => {};
    afterEach(() => { stop(); document.body.innerHTML = ""; });

    it("renames what is on the page and what comes later, and puts it back", async () => {
        document.body.innerHTML = '<p id="a" title="YourVoiceOS help">Use YourVoiceOS</p><code id="c">YourVoiceOS</code><p id="k" data-keep-name>Powered by YourVoiceOS</p><textarea id="t">YourVoiceOS</textarea>';
        const get = (id: string) => document.getElementById(id)!;
        stop = brandTexts(document.body, "Acme");
        expect(get("a").textContent).toBe("Use Acme");
        expect(get("a").title).toBe("Acme help");
        expect([get("c"), get("k"), get("t")].map((e) => e.textContent)).toEqual(["YourVoiceOS", "Powered by YourVoiceOS", "YourVoiceOS"]);

        document.body.insertAdjacentHTML("beforeend", '<div role="dialog"><b id="d">YourVoiceOS calls</b><input id="i" placeholder="YourVoiceOS" value="YourVoiceOS"></div>');
        get("a").firstChild!.nodeValue = "Open YourVoiceOS now";
        await tick();
        expect(get("d").textContent).toBe("Acme calls");
        expect((get("i") as HTMLInputElement).placeholder).toBe("Acme");
        expect((get("i") as HTMLInputElement).value).toBe("YourVoiceOS");
        expect(get("a").textContent).toBe("Open Acme now");

        stop();
        expect(get("a").textContent).toBe("Open YourVoiceOS now");
        expect(get("a").title).toBe("YourVoiceOS help");
        expect(get("d").textContent).toBe("YourVoiceOS calls");
    });
});

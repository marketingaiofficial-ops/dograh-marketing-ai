# /// script
# requires-python = ">=3.11"
# dependencies = ["markdown-it-py==3.0.0"]
# ///
"""Turn the guides in docs/ into the dashboard's own Help pages.

    uv run ui/scripts/build-help-pages.py

Writes ui/src/help/pages.json, which /help serves. Run it again after docs/
changes (for example after taking a new upstream release). docs/ itself stays
as upstream wrote it: names are changed and hosted-only advice is dropped here.
"""

import html
import json
import re
import textwrap
from pathlib import Path

from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
OUTPUT = ROOT / "ui" / "src" / "help" / "pages.json"

# Replaced with the address people use when a page is shown.
API_HOST = "__API_HOST__"

SKIP = {
    # Installing and running the open source project, not using the dashboard.
    "getting-started/index",
    "getting-started/prerequisites",
    "getting-started/troubleshooting",
    "integrations/telephony/custom",
}
RENAME = {
    "core-concepts/how-dograh-works": "core-concepts/how-it-works",
    "integrations/telephony/dograh-sip": "integrations/telephony/sip",
}
# Whole sections about connecting a separate installation to a hosted account.
SKIP_SECTIONS = {
    "configurations/inference-providers": ["Connect a self-hosted installation"],
    "integrations/tuner": ["Self-hosted deployments"],
}
# Sentences that would be untrue or confusing under our own name: values the
# system still generates with its technical prefix, and hosted-account advice.
EDITS = {
    "getting-started/first-agent": [
        (r"<Note>\nUsing the hosted platform[\s\S]*?</Note>\n", ""),
        (
            r"Go to \[app\.dograh\.com/workflow\]\([^)]*\)",
            "Open [Agents](https://app.dograh.com/workflow)",
        ),
    ],
    "configurations/api-keys": [
        (
            r"The option to create the Keys are in [^\n]*",
            "Create both kinds of key on the [API keys](https://app.dograh.com/api-keys) page.",
        ),
        (r"<Note>\nYou can use a Service Key created in[\s\S]*?</Note>\n", ""),
        (r"<Warning>\nService Keys are scoped to[\s\S]*?</Warning>\n?", ""),
    ],
    "configurations/inference-providers": [
        (r"When you upgrade an existing deployment,[^\n]*\n", ""),
    ],
    "voice-agent/pre-call-data-fetch": [
        (
            r"an `Idempotency-Key` header such as `dograh-pre-call-456`",
            "an `Idempotency-Key` header that is unique to the call",
        ),
    ],
    "integrations/mcp": [
        (r"  - Hosted: (`[^`]*`)\n  - Self-hosted: [^\n]*\n", r"  - \1\n"),
    ],
    "integrations/telephony/asterisk-ari": [
        (r"dograh_a1b2c3d4e5f6", "app_a1b2c3d4e5f6"),
        (r'  <Tab title="Self-hosted">[\s\S]*?</Tab>\n', ""),
        (r'<Tab title="Dograh Cloud">', '<Tab title="">'),
    ],
    "integrations/telephony/cloudonix": [
        (r"\?affiliate=DOGRAH", ""),
        (
            r"application is named `dograh-<random>` — its name is",
            "application's name is",
        ),
    ],
    "integrations/telephony/webhooks": [
        (r"## Local Development\n[\s\S]*?(?=^## )", ""),
    ],
}
CALLOUTS = {"Note": "note", "Tip": "tip", "Info": "note", "Warning": "warning"}
DROPPED_TAGS = "AccordionGroup|CardGroup|CodeGroup|Tabs|Steps|Frame|Columns"

md = MarkdownIt("commonmark", {"html": True}).enable("table")


def new_slug(slug: str) -> str:
    return RENAME.get(slug, slug)


def guide_groups() -> list[tuple[str, list[str]]]:
    """The Guides tab of docs.json, one flat list of pages per top-level group."""

    def pages(node) -> list[str]:
        if isinstance(node, str):
            return [node]
        return [slug for child in node["pages"] for slug in pages(child)]

    tabs = json.loads((DOCS / "docs.json").read_text())["navigation"]["tabs"]
    guides = next(tab for tab in tabs if tab["tab"] == "Guides")
    groups = []
    for group in guides["groups"]:
        kept = [slug for slug in pages(group) if slug not in SKIP]
        if kept:
            groups.append((group["group"], kept))
    return groups


def rename(text: str) -> str:
    """Our names and addresses, in prose and code alike."""
    for old, new in (
        ("https://app.dograh.com", ""),
        ("api.dograh.com", API_HOST),
        ("your-dograh-instance", API_HOST),
        ("DograhWidget", "YourVoiceOSWidget"),
        ("Dograh Cloud's", "YourVoiceOS's"),
        ("Dograh Cloud ", "YourVoiceOS "),
        ("DOGRAH_", "YOURVOICEOS_"),
        ("Dograh", "YourVoiceOS"),
        ("data-dograh-context", "data-yourvoiceos-context"),
        ("dograh", "yourvoiceos"),
    ):
        text = text.replace(old, new)
    return text


def drop_hosted_only(text: str) -> str:
    """Drop sentences that tell hosted and self-hosted readers apart."""
    marker = re.compile(
        r"self[- ]host|setup_remote|localhost:3010|hosted version|github\.com/dograh-hq",
        re.I,
    )
    blocks = []
    for block in re.split(r"(\n\s*\n)", text):
        if not marker.search(block) or "Self-Hosted" in block:
            blocks.append(block)
            continue
        lines, item = [], []
        # A list item and its continuation lines are one unit.
        for line in block.split("\n"):
            if re.match(r"\s*([-*]|\d+\.)\s", line) and item:
                lines.append("\n".join(item))
                item = []
            item.append(line)
        lines.append("\n".join(item))
        kept = []
        for unit in lines:
            if marker.search(unit):
                parts = re.split(r"(?<=[.?!])(\s+)(?=[A-Z*`\[])", unit)
                unit = "".join(
                    s + (parts[i + 1] if i + 1 < len(parts) else "")
                    for i, s in enumerate(parts)
                    if i % 2 == 0 and not marker.search(s)
                ).rstrip()
            if unit.strip():
                kept.append(unit)
        blocks.append("\n".join(kept))
    return "".join(blocks)


def fix_link(slug: str, known: set[str], href: str) -> str | None:
    """Where a link should go in Help, or None to keep only its text."""
    if href.startswith("#"):
        return href
    if re.match(r"(https?:)?//", href) or href.startswith("mailto:"):
        if re.match(r"https?://app\.dograh\.com/", href):
            return re.sub(r"https?://app\.dograh\.com", "", href)
        return None if "dograh" in href or "youtube.com" in href else href
    path, _, anchor = href.partition("#")
    if path.startswith("/"):
        target = path.strip("/")
    else:
        parts = slug.split("/")[:-1]
        for piece in path.split("/"):
            if piece == "..":
                parts = parts[:-1]
            elif piece not in ("", "."):
                parts.append(piece)
        target = "/".join(parts)
    target = target.removesuffix(".mdx").removesuffix(".md")
    if target not in known:
        return None
    return f"/help/{new_slug(target)}" + (f"#{anchor}" if anchor else "")


def attribute(tag: str, name: str) -> str:
    match = re.search(rf'{name}="([^"]*)"', tag)
    return match.group(1) if match else ""


def convert_components(text: str, slug: str, known: set[str]) -> str:
    """Mintlify components to plain HTML around Markdown."""
    text = re.sub(
        rf"""^[ \t]*</?(?:{DROPPED_TAGS})\b(?:"[^"]*"|[^">])*>[ \t]*$""",
        "",
        text,
        flags=re.M,
    )
    text = re.sub(r"<(?:img|iframe)\b[\s\S]*?(?:/>|</iframe>|>)", "", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    names = "|".join([*CALLOUTS, "Accordion", "Card", "Tab", "Step"])
    inner = re.compile(
        rf"^([ \t]*)<({names})\b([^>]*)>((?:(?!<(?:{names})\b)[\s\S])*?)</\2>", re.M
    )

    def replace(match: re.Match) -> str:
        indent, name, attrs, body = match.groups()
        body = textwrap.dedent(body.strip("\n")).strip()
        title = attribute(attrs, "title")
        if name in CALLOUTS:
            out = f'<div class="help-{CALLOUTS[name]}">\n\n{body}\n\n</div>'
        elif name == "Accordion":
            out = f"<details><summary>{html.escape(title)}</summary>\n\n{body}\n\n</details>"
        elif name == "Card":
            href = attribute(attrs, "href")
            target = fix_link(slug, known, href) if href else None
            if href and not target:
                return ""
            head = f"[{title}]({href})" if target else f"**{title}**"
            body = " ".join(body.split())
            out = f"- {head}" + (f": {body}" if body else "")
        else:
            out = f"**{title}**\n\n{body}" if title else body
        return "\n" + textwrap.indent(out, indent) + "\n"

    while True:
        text, count = inner.subn(replace, text)
        if not count:
            return text


def heading_id(text: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "-", html.unescape(text).lower()).strip("-")


def convert(slug: str, known: set[str]) -> dict:
    raw = (DOCS / f"{slug}.mdx").read_text()
    _, front, body = raw.split("---\n", 2)
    for pattern, new in EDITS.get(slug, []):
        body, count = re.subn(pattern, new, body, flags=re.M)
        assert count, f"{slug}: the guide changed, review the edit for {pattern!r}"
    meta = dict(re.findall(r'^(\w+):\s*"?(.*?)"?\s*$', front, flags=re.M))

    # Code is set aside so that only prose is rewritten.
    fences: list[str] = []

    def stash(match: re.Match) -> str:
        fences.append(match.group(0))
        return f"{match.group(1)}@@FENCE{len(fences) - 1}@@"

    body = re.sub(
        r"^([ \t]*)(`{3,})[^\n]*\n[\s\S]*?^[ \t]*\2[ \t]*$", stash, body, flags=re.M
    )
    for title in SKIP_SECTIONS.get(slug, []):
        body, count = re.subn(
            rf"^(#+) {title}[^\n]*\n[\s\S]*?(?=^#{{1,3}} |\Z)", "", body, flags=re.M
        )
        assert count == 1, (slug, title)
    body = convert_components(body, slug, known)
    body = drop_hosted_only(body)

    def link(match: re.Match) -> str:
        target = fix_link(slug, known, match.group(2))
        return f"[{match.group(1)}]({target})" if target else match.group(1)

    body = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, body)

    def unstash(match: re.Match) -> str:
        indent, fence = match.group(1), fences[int(match.group(2))]
        # "```bash title" → "```bash"; the site shows titles on code tabs.
        fence = re.sub(r"^([ \t]*`{3,}\w*)[^\n]*", r"\1", fence, count=1)
        return textwrap.indent(textwrap.dedent(fence), indent)

    body = re.sub(r"^([ \t]*)@@FENCE(\d+)@@", unstash, body, flags=re.M)
    assert "@@FENCE" not in body, slug

    out = md.render(rename(body))
    out = re.sub(
        r"<h([1-4])>(.*?)</h\1>",
        lambda m: (
            f'<h{m[1]} id="{heading_id(re.sub("<[^>]+>", "", m[2]))}">{m[2]}</h{m[1]}>'
        ),
        out,
    )
    out = re.sub(
        r'<a href="(https?://[^"]*)"',
        r'<a href="\1" target="_blank" rel="noopener noreferrer"',
        out,
    )
    out = re.sub(r'<div class="help-(?:note|tip|warning)">\s*</div>', "", out)
    out = re.sub(r"<li>\s*</li>\n?", "", out)
    return {
        "slug": new_slug(slug),
        "title": rename(meta["title"]),
        "description": rename(meta.get("description", "")),
        "html": out.strip(),
    }


def main() -> None:
    groups = guide_groups()
    known = {slug for _, slugs in groups for slug in slugs}
    result = [
        {"title": title, "pages": [convert(slug, known) for slug in slugs]}
        for title, slugs in groups
    ]
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    print(f"Wrote {len(known)} pages to {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

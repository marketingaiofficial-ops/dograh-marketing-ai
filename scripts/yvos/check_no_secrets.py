"""YourVoiceOS (fork add-on): refuse to publish an image that carries secrets.

Used by .github/workflows/yvos-build-images.yml. Standard library only.

    python scripts/yvos/check_no_secrets.py source
    python scripts/yvos/check_no_secrets.py image yourvoiceos-api.tar

``source`` checks every file git tracks in this repository. ``image`` checks a
``docker save`` archive: every layer (so a file that a later step deleted is
still found), plus the image's own settings and build history.

It looks for files that should never ship (.env, key files, database dumps,
the PC's own folders) and for text shaped like a real key. A finding names the
file and the rule and never prints the matched text, because build logs of a
public repository are public. Any finding exits with status 1.
"""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import tarfile
from collections.abc import Iterator
from pathlib import Path, PurePosixPath

# Names that must not be published, wherever they are.
FORBIDDEN_NAMES = [
    re.compile(r"(^|/)\.env(\.(?!example$|test\.example$)[^/]+)?$"),
    re.compile(r"(^|/)[^/]+\.env$"),
    re.compile(r"(^|/)(id_rsa|id_ed25519|id_ecdsa|\.pgpass|\.git-credentials)$"),
    re.compile(r"(^|/)\.docker/config\.json$"),
    re.compile(r"\.(dump|rdb|sqlite3?|p12|pfx|7z)$", re.IGNORECASE),
    re.compile(r"(^|/)yvos-secrets[^/]*$"),
    re.compile(r"(^|/)backup-password[^/]*$"),
]

# Text shaped like a real credential.
SECRET_TEXT = {
    "private key": re.compile(
        rb"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----(?:\\n|\s)+[A-Za-z0-9+/=]{40,}"
    ),
    "AWS access key": re.compile(rb"\bAKIA[0-9A-Z]{16}\b"),
    "Google API key": re.compile(rb"\bAIza[0-9A-Za-z_-]{35}\b"),
    "GitHub token": re.compile(
        rb"\b(?:gh[pousr]_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{60,})\b"
    ),
    "OpenAI or Anthropic key": re.compile(
        rb"\bsk-(?:proj-|ant-|or-)[A-Za-z0-9_-]{32,}|\bsk-[A-Za-z0-9]{40,}\b"
    ),
    "Sarvam or ElevenLabs key": re.compile(
        rb"\bsk_(?:[a-z0-9]{8}_[A-Za-z0-9]{20,}|[a-f0-9]{40,})\b"
    ),
    "Slack token": re.compile(rb"\bxox[abprs]-[0-9A-Za-z-]{20,}"),
    "Groq key": re.compile(rb"\bgsk_[A-Za-z0-9]{40,}\b"),
    "GoHighLevel token": re.compile(
        rb"\bpit-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b"
    ),
    "Brevo key": re.compile(rb"\bx(?:keysib|smtpsib)-[0-9a-f]{40,}"),
    "Razorpay live key": re.compile(rb"\brzp_live_[A-Za-z0-9]{10,}\b"),
    "Cloudflare tunnel token": re.compile(rb"\beyJhIjoi[A-Za-z0-9+/=_-]{80,}"),
}

# Settings in an image that may only be empty.
SECRET_SETTING = re.compile(
    r"(PASSWORD|SECRET|TOKEN|API_KEY|PRIVATE_KEY|DATABASE_URL|CREDENTIALS)",
    re.IGNORECASE,
)

# Published packages from npm and PyPI. They hold sample keys in their own docs
# and are the same for everyone; their file names are still checked.
THIRD_PARTY = re.compile(r"(^|/)(node_modules|site-packages)/")
# The base image's own system files. Only our build writes outside of these.
SYSTEM = re.compile(r"^(usr|lib|lib64|bin|sbin|var/lib|etc/ssl)/")

# Made-up keys that Dograh's own tests use to prove that keys get masked.
KNOWN_SAMPLES = {
    ("api/tests/test_workflow_qa_masking.py", "OpenAI or Anthropic key"),
}

MAX_TEXT_BYTES = 20 * 1024 * 1024


def check_file(name: str, data: bytes | None) -> list[str]:
    """Rules that one file breaks. ``data`` is None when it was not read."""
    found = []
    path = PurePosixPath(name).as_posix().lstrip("/")
    in_package = bool(THIRD_PARTY.search(path) or SYSTEM.match(path))
    if not in_package and any(rule.search(path) for rule in FORBIDDEN_NAMES):
        found.append("file that must not be published")
    if data is not None and not in_package:
        in_repo = path.removeprefix("app/")
        found += [
            label
            for label, rule in SECRET_TEXT.items()
            if rule.search(data) and (in_repo, label) not in KNOWN_SAMPLES
        ]
    return found


def source_files(root: Path) -> Iterator[tuple[str, bytes]]:
    listed = subprocess.run(
        ["git", "ls-files", "-z"], cwd=root, check=True, capture_output=True
    ).stdout
    for raw in listed.split(b"\0"):
        path = root / raw.decode()
        if raw and path.is_file() and not path.is_symlink():
            yield raw.decode(), path.read_bytes()


def image_findings(archive: Path) -> tuple[int, list[tuple[str, str]]]:
    count = 0
    findings: list[tuple[str, str]] = []
    with tarfile.open(archive) as outer:

        def member(name: str) -> io.BufferedReader:
            handle = outer.extractfile(name)
            if handle is None:
                raise ValueError(f"{name} is missing from the image archive")
            return handle

        manifests = json.load(member("manifest.json"))
        for manifest in manifests:
            config = json.load(member(manifest["Config"]))
            for setting in (config.get("config") or {}).get("Env") or []:
                key, _, value = setting.partition("=")
                if value and SECRET_SETTING.search(key):
                    findings.append((f"image setting {key}", "has a value"))
            for part in ("config", "history"):
                text = json.dumps(config.get(part)).encode()
                for label, rule in SECRET_TEXT.items():
                    if rule.search(text):
                        findings.append((f"image {part}", label))
            for layer in manifest["Layers"]:
                with tarfile.open(fileobj=member(layer), mode="r:*") as files:
                    for entry in files:
                        if not entry.isfile():
                            continue
                        count += 1
                        data = None
                        if entry.size <= MAX_TEXT_BYTES:
                            handle = files.extractfile(entry)
                            data = handle.read() if handle else None
                        for problem in check_file(entry.name, data):
                            findings.append((entry.name, problem))
    if not count:
        raise ValueError("the image archive holds no files, so nothing was checked")
    return count, findings


def main(argv: list[str]) -> int:
    if argv[:1] == ["source"] and len(argv) == 1:
        count = 0
        findings = []
        for name, data in source_files(Path.cwd()):
            count += 1
            findings += [(name, problem) for problem in check_file(name, data)]
    elif argv[:1] == ["image"] and len(argv) == 2:
        count, findings = image_findings(Path(argv[1]))
    else:
        print(__doc__)
        return 2
    for name, problem in findings:
        print(f"FOUND {problem}: {name}")
    print(f"Checked {count} files: {len(findings)} problem(s).")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

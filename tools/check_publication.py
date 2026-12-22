"""Check the staged tree, including force-added files. Never print matched values."""

import argparse
import re
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

ROOT = {
    ".gitattributes",
    ".gitignore",
    ".githooks/pre-commit",
    "README.md",
    "AGENTS.md",
    "SECURITY.md",
    "pyproject.toml",
    "uv.lock",
}
PUBLIC = re.compile(
    r"(?:(?:tickerlab|tools|tests)/\w+\.py|docs/[\w-]+\.md|\.github/workflows/[\w-]+\.yml)",
    re.ASCII,
)
PRIVATE = re.compile(
    r"""(?ix)
    (?: [a-z]:[\\/](?!/) | [\\/] (?:users|home|root|documents\ and\ settings)[\\/]
       | file:[/][/] | \\\\[a-z0-9._-]+\\ | [/]private/var/ | [/]var/folders/ )
    | [a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}\b
    | https?://[^/\s]+@
    | -----BEGIN\ (?:[A-Z0-9]+\ )*PRIVATE\ KEY-----
    | \b(?:github_pat_|gh[pousr]_|sk-proj-|AKIA)[a-z0-9_-]{16,}
    | \b(?:api[_-]?key|password|access[_-]?token|client[_-]?secret)\s*[:=]\s*["'][^"'\s]{6,}
    """
)


def git(*args):
    return subprocess.check_output(["git", *args])


def public_name(name):
    return name in ROOT or bool(PUBLIC.fullmatch(name))


def check_text(data):
    if b"\x00" in data or len(data) > 1024 * 1024:
        raise ValueError("Binary or oversized file")
    text = data.decode("utf-8")
    match = PRIVATE.search(text)
    if match:
        line = text.count("\n", 0, match.start()) + 1
        raise ValueError(f"Possible private identifier or secret on line {line}")
    return text


def check_lock(text):
    for pkg in tomllib.loads(text)["package"]:
        if pkg["source"] == {"editable": "."} and pkg["name"] == "tickerlab-local":
            continue
        if pkg["source"] != {"registry": "https://pypi.org/simple"}:
            raise ValueError("Unexpected package source")
        for item in [*pkg.get("wheels", []), *([pkg["sdist"]] if "sdist" in pkg else [])]:
            url = urlsplit(item["url"])
            if (
                url.scheme != "https"
                or url.netloc != "files.pythonhosted.org"
                or url.query
                or url.fragment
                or not re.fullmatch(r"sha256:[0-9a-f]{64}", item.get("hash", ""))
            ):
                raise ValueError("Unexpected dependency URL or missing digest")


def check_index():
    ignored = subprocess.run(
        ["git", "check-ignore", "--no-index", "--stdin", "-z"],
        input=git("ls-files", "-z"),
        capture_output=True,
        check=False,
    )
    if ignored.returncode != 1:
        raise ValueError(
            "Check ignored files in the index with git ls-files -ci --exclude-standard"
        )
    count = 0
    for entry in git("ls-files", "--stage", "-z").split(b"\0"):
        if not entry:
            continue
        info, path = entry.split(b"\t", 1)
        mode, oid, stage = info.split()
        name = path.decode("utf-8")
        if not public_name(name) or mode not in (b"100644", b"100755") or stage != b"0":
            raise ValueError(f"Non-public file at index entry {count + 1}. Review git status.")
        try:
            text = check_text(git("cat-file", "blob", oid.decode()))
            if name == "uv.lock":
                check_lock(text)
        except ValueError as exc:
            raise ValueError(f"{name}: {exc}") from None
        count += 1
    print(f"Checked {count} staged files.")


def check_wheel(path):
    with zipfile.ZipFile(path) as wheel:
        expected = set(git("ls-files", "tickerlab/*.py").decode().splitlines())
        if not expected or not expected.issubset(wheel.namelist()):
            raise ValueError("Missing package files")
        for name in wheel.namelist():
            if name not in expected and not re.fullmatch(
                r"tickerlab_local-[\w.]+\.dist-info/(METADATA|WHEEL|RECORD|entry_points.txt|top_level.txt)",
                name,
            ):
                raise ValueError("Unexpected wheel entry")
            check_text(wheel.read(name))
    print("Wheel checked.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--wheel", type=Path)
    args = parser.parse_args()
    try:
        if args.wheel:
            check_wheel(args.wheel)
        else:
            check_index()
    except ValueError as error:
        sys.exit(str(error))

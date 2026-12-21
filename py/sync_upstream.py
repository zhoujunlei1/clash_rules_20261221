#!/usr/bin/env python3
"""Refresh the upstream-derived blocks inside ``source_rules.txt``.

``source_rules.txt`` is the single source of truth for the generated rule
files, but a large part of it is derived from public upstream projects.  Those
derived parts live in one managed block per group::

    # >>> upstream >>>
    # 自动同步区块 —— 由 py/sync_upstream.py 生成，请勿手工编辑
    DOMAIN-SUFFIX,openai.com
    ...
    # <<< upstream <<<

``py/upstream_sources.json`` declares where every block comes from.  Running
this script refreshes all blocks from the network; ``--check`` reports drift
without touching the file.  The GitHub Actions workflow
``.github/workflows/sync-upstream.yml`` runs it on a schedule, so the rules
follow the upstream projects automatically.

Hand-written rules always win: an upstream rule is dropped when a manual
rule in any group already uses the same value.

Usage:
    python py/sync_upstream.py            # refresh the managed blocks
    python py/sync_upstream.py --check    # report drift, exit 1 when stale
    python py/sync_upstream.py --adopt    # drop manual rules now covered by upstream
    python py/sync_upstream.py --summary  # print per-source rule counts only
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))

from generate_rules import GROUPS, GROUP_BY_NAME  # noqa: E402


ROOT = Path(__file__).resolve().parent.parent
SOURCE_FILE = ROOT / "source_rules.txt"
MANIFEST_FILE = Path(__file__).resolve().parent / "upstream_sources.json"

BEGIN_MARK = "# >>> upstream >>>"
END_MARK = "# <<< upstream <<<"
BLOCK_NOTE = "# 自动同步区块 —— 由 py/sync_upstream.py 生成，请勿手工编辑"

DOMAIN_TYPES = {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "DOMAIN-REGEX"}
IP_TYPES = {"IP-CIDR", "IP-CIDR6", "SRC-IP-CIDR"}
SUPPORTED_TYPES = DOMAIN_TYPES | IP_TYPES | {"SRC-PORT", "DST-PORT"}

# Upstream tags that mark a domain as advertising or telemetry: never useful
# for a routing ruleset, so they are dropped during normalization.
DROP_TAGS = {"ads", "telemetry"}


@dataclass(frozen=True)
class Source:
    """One upstream rule list and where its rules belong."""

    id: str
    format: str
    group: str
    url: str
    type: str = "DOMAIN-SUFFIX"
    file: str = ""
    exclude: tuple[str, ...] = field(default_factory=tuple)


def fetch(url: str, attempts: int = 3) -> str:
    """Download a URL, retrying a few times before giving up."""
    request = urllib.request.Request(url, headers={"User-Agent": "clash-rules-sync/1.0"})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return response.read().decode("utf-8")
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            if attempt == attempts - 1:
                raise RuntimeError(f"failed to fetch {url}: {exc}") from exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"failed to fetch {url}")


class V2flyResolver:
    """Resolve ``include:`` chains inside a domain-list-community data file."""

    def __init__(self, base: str, index_url: str) -> None:
        self.base = base
        self.index_url = index_url
        self._cache: dict[str, str | None] = {}
        self._names: list[str] | None = None

    def _read(self, name: str) -> str | None:
        if name in self._cache:
            return self._cache[name]
        try:
            text = fetch(f"{self.base}/{quote(name)}")
        except RuntimeError:
            text = None
        self._cache[name] = text
        return text

    def names(self) -> list[str]:
        """All data file names, needed to expand ``include:!suffix``."""
        if self._names is None:
            payload = json.loads(fetch(self.index_url))
            self._names = [
                item["path"][len("data/"):]
                for item in payload.get("tree", [])
                if item.get("type") == "blob" and item["path"].startswith("data/")
            ]
        return self._names

    def collect(self, name: str, seen: set[str] | None = None) -> list[tuple[str, str]]:
        """Return ``(kind, value)`` pairs for a data file, includes expanded."""
        seen = seen if seen is not None else set()
        key = name.lower()
        if key in seen:
            return []
        seen.add(key)
        text = self._read(name)
        if text is None:
            return []
        entries: list[tuple[str, str]] = []
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            if line.startswith("include:"):
                target = line[len("include:"):].strip()
                if target.startswith("!"):
                    suffix = target[1:].lower()
                    for candidate in self.names():
                        if candidate.lower().endswith(suffix):
                            continue
                        entries.extend(self.collect(candidate, set(seen)))
                else:
                    entries.extend(self.collect(target, set(seen)))
                continue
            if line.startswith("regexp:"):
                continue
            tags = {token[1:].lower() for token in line.split() if token.startswith("@")}
            if tags & DROP_TAGS:
                continue
            body = line.split()[0]
            if body.startswith("full:"):
                entries.append(("full", body[len("full:"):].lower()))
            elif body.startswith("domain:"):
                entries.append(("domain", body[len("domain:"):].lower()))
            else:
                entries.append(("domain", body.lower()))
        return entries


def normalise_source(source: Source, resolver: V2flyResolver | None) -> list[tuple[str, str]]:
    """Turn one upstream file into ``(type, value)`` rule tuples."""
    if source.format == "v2fly":
        assert resolver is not None
        entries = resolver.collect(source.file)
        rules = []
        for kind, value in entries:
            rule_type = "DOMAIN" if kind == "full" else source.type
            rules.append((rule_type, value))
        return rules

    text = fetch(source.url)
    rules: list[tuple[str, str]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if source.format == "clash":
            match = re.match(r"^-\s*([A-Z][A-Z0-9-]*),\s*(.+)$", line)
        else:
            match = re.match(r"^([A-Z][A-Z0-9-]*),\s*(.+)$", line)
        if not match:
            continue
        rule_type, value = match.group(1), match.group(2).split(",")[0].strip()
        if rule_type not in SUPPORTED_TYPES:
            continue
        rules.append((rule_type, value.lower()))
    return rules


def load_sources() -> tuple[list[Source], dict]:
    manifest = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
    sources = []
    for entry in manifest["sources"]:
        url = entry.get("url", "")
        if entry["format"] == "v2fly":
            url = f"{manifest['v2fly_base']}/{quote(entry['file'])}"
        sources.append(
            Source(
                id=entry["id"],
                format=entry["format"],
                group=entry["group"],
                url=url,
                type=entry.get("type", "DOMAIN-SUFFIX"),
                file=entry.get("file", ""),
                exclude=tuple(entry.get("exclude", [])),
            )
        )
    return sources, manifest


def split_blocks(text: str) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Split ``source_rules.txt`` into manual rules and managed-block rules."""
    manual: dict[str, list[str]] = {}
    managed: dict[str, list[str]] = {}
    current: str | None = None
    inside = False
    for raw in text.splitlines():
        line = raw.strip()
        header = re.match(r"^#\s*group:\s*(.+?)\s*$", line)
        if header:
            current = header.group(1)
            manual.setdefault(current, [])
            managed.setdefault(current, [])
            inside = False
            continue
        if line == BEGIN_MARK:
            inside = True
            continue
        if line == END_MARK:
            inside = False
            continue
        if not line or line.startswith("#"):
            continue
        if current is None:
            continue
        (managed if inside else manual)[current].append(line)
    return manual, managed


def build_blocks(
    sources: list[Source],
    manifest: dict,
    manual: dict[str, list[str]],
) -> tuple[dict[str, list[tuple[str, str]]], list[str]]:
    """Merge every upstream source into the rule block of its target group."""
    resolver = None
    if any(source.format == "v2fly" for source in sources):
        resolver = V2flyResolver(manifest["v2fly_base"], manifest["v2fly_index"])

    notes: list[str] = []
    candidates: dict[str, list[tuple[str, str]]] = {}
    for source in sources:
        rules = normalise_source(source, resolver)
        kept = []
        for rule_type, value in rules:
            if any(re.search(pattern, value) for pattern in source.exclude):
                continue
            kept.append((rule_type, value))
        bucket = candidates.setdefault(source.group, [])
        bucket.extend(kept)
        notes.append(f"{source.id:<34} {len(kept):>5} rules -> {source.group}")

    return candidates, notes


def dedupe(
    candidates: dict[str, list[tuple[str, str]]],
    manual: dict[str, list[str]],
) -> dict[str, list[str]]:
    """Keep the highest-priority rule for every value across all groups."""
    # A manual rule in any group outranks every upstream rule.
    manual_values: set[str] = set()
    for rules in manual.values():
        for rule in rules:
            manual_values.add(rule.split(",", 1)[1].strip().lower())

    blocks: dict[str, list[str]] = {}
    claimed: set[str] = set()
    for group in GROUPS:
        bucket = candidates.get(group.name, [])
        seen: set[str] = set()
        rules: list[str] = []
        for rule_type, value in bucket:
            if value in manual_values or value in claimed or value in seen:
                continue
            seen.add(value)
            claimed.add(value)
            rules.append(f"{rule_type},{value}")
        blocks[group.name] = rules
    return blocks


def render_source(manual: dict[str, list[str]], blocks: dict[str, list[str]]) -> str:
    """Rebuild ``source_rules.txt`` with the managed blocks replaced."""
    out: list[str] = []
    for group in GROUPS:
        out.append(f"# group: {group.name}")
        out.extend(manual.get(group.name, []))
        rules = blocks.get(group.name, [])
        if rules:
            out.append("")
            out.append(BEGIN_MARK)
            out.append(BLOCK_NOTE)
            out.extend(rules)
            out.append(END_MARK)
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def adopt_manual(
    manual: dict[str, list[str]],
    candidates: dict[str, list[tuple[str, str]]],
) -> dict[str, list[str]]:
    """Drop manual rules that the same group's upstream block already provides.

    Adoption is group-scoped on purpose: a value that only exists in another
    group's upstream list must stay in the group the user put it in, or it
    would silently drift to a different policy.
    """
    result = {}
    for group, rules in manual.items():
        upstream_values = {value.lower() for _, value in candidates.get(group, [])}
        kept = []
        for rule in rules:
            value = rule.split(",", 1)[1].strip().lower()
            if value in upstream_values:
                continue
            kept.append(rule)
        result[group] = kept
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="report drift without writing")
    parser.add_argument("--adopt", action="store_true", help="drop manual rules covered by upstream")
    parser.add_argument("--summary", action="store_true", help="print per-source counts only")
    args = parser.parse_args()

    sources, manifest = load_sources()
    for source in sources:
        if source.group not in GROUP_BY_NAME:
            print(f"ERROR: source {source.id} targets unknown group {source.group}", file=sys.stderr)
            return 1

    text = SOURCE_FILE.read_text(encoding="utf-8")
    manual, _ = split_blocks(text)
    candidates, notes = build_blocks(sources, manifest, manual)

    if args.summary:
        print("\n".join(notes))
        return 0

    if args.adopt:
        manual = adopt_manual(manual, candidates)

    blocks = dedupe(candidates, manual)

    new_text = render_source(manual, blocks)
    if args.check:
        if new_text != text:
            print("ERROR: source_rules.txt is out of date with the upstream sources.")
            print("       run: python py/sync_upstream.py")
            return 1
        print("source_rules.txt is in sync with the upstream sources.")
        return 0

    if new_text == text:
        print("Upstream sources are already in sync.")
    else:
        SOURCE_FILE.write_text(new_text, encoding="utf-8", newline="\n")
        print("Updated source_rules.txt.")
    print("\n".join(notes))
    total = sum(len(rules) for rules in blocks.values())
    print(f"\n{total} upstream rules across {len(GROUPS)} groups.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

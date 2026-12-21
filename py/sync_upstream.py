#!/usr/bin/env python3
"""Refresh the upstream-derived blocks inside ``source_rules.txt``.

``source_rules.txt`` is the single source of truth for the generated rule
files.  It is organised on three levels: a group, the apps inside that group
and the rules of each app::

    # group: Social
    # app: Facebook
    DOMAIN-SUFFIX,meta.com          <- hand-written rule
    # >>> upstream >>>
    # 自动同步区块 —— 由 py/sync_upstream.py 生成，请勿手工编辑
    DOMAIN-SUFFIX,facebook.com
    ...                              <- managed block, regenerated
    # <<< upstream <<<

``py/upstream_sources.json`` declares the apps and the upstream file behind
each one.  Running this script refreshes every managed block from the
network; ``--check`` reports drift without touching the file.  The GitHub
Actions workflow ``.github/workflows/sync-upstream.yml`` runs it on a
schedule, so the rules follow the upstream projects automatically.

Hand-written rules always win: an upstream rule is dropped when a manual
rule in any app already uses the same value.

Usage:
    python py/sync_upstream.py            # refresh the managed blocks
    python py/sync_upstream.py --check    # report drift, exit 1 when stale
    python py/sync_upstream.py --adopt    # drop manual rules now covered by upstream
    python py/sync_upstream.py --summary  # print per-source rule counts only
"""

from __future__ import annotations

import argparse
import http.client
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
class App:
    """One application inside a group, and the rule files it owns."""

    key: str          # stable key used in the manifest and in file names
    group: str        # owning group
    label: str        # display name
    note: str         # one-line description


@dataclass(frozen=True)
class Source:
    """One upstream rule list and the app it feeds."""

    id: str
    format: str
    app: str
    url: str
    type: str = "DOMAIN-SUFFIX"
    file: str = ""
    exclude: tuple[str, ...] = field(default_factory=tuple)


def fetch(url: str, attempts: int = 6) -> str:
    """Download a URL, retrying a few times before giving up."""
    request = urllib.request.Request(url, headers={"User-Agent": "clash-rules-sync/1.0"})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return response.read().decode("utf-8")
        except (urllib.error.URLError, OSError, TimeoutError, http.client.HTTPException) as exc:
            if attempt == attempts - 1:
                raise RuntimeError(f"failed to fetch {url}: {exc}") from exc
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"failed to fetch {url}")


class V2flyReader:
    """Read one ``domain-list-community`` data file.

    The upstream files form a tree through ``include:`` lines.  Every file is
    registered as its own manifest entry, so this reader never recurses: it
    returns the file's own rules plus the names it includes, and the caller
    checks that every included file is registered.
    """

    def __init__(self, base: str) -> None:
        self.base = base
        self._cache: dict[str, tuple[list[tuple[str, str]], list[str]]] = {}

    @property
    def children(self) -> dict[str, list[str]]:
        """``file -> included files`` for every file read so far."""
        return {name: kids for name, (_, kids) in self._cache.items()}

    def read(self, name: str) -> tuple[list[tuple[str, str]], list[str]]:
        """Return ``(entries, include children)`` for one data file."""
        if name in self._cache:
            return self._cache[name]
        text = fetch(f"{self.base}/{quote(name)}")
        entries: list[tuple[str, str]] = []
        children: list[str] = []
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            if line.startswith("include:"):
                children.append(line[len("include:"):].strip())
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
        self._cache[name] = (entries, children)
        return self._cache[name]


def normalise_source(source: Source, reader: V2flyReader | None) -> list[tuple[str, str]]:
    """Turn one upstream file into ``(type, value)`` rule tuples."""
    if source.format == "v2fly":
        assert reader is not None
        entries, _ = reader.read(source.file)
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


def expand_v2fly(
    name: str,
    reader: V2flyReader,
    file_app: dict[str, str],
    file_type: dict[str, str],
    file_excludes: dict[str, tuple[str, ...]],
    file_group: dict[str, str],
    group: str,
) -> list[tuple[str, str, str]]:
    """Expand one data file into ``(type, value, app)`` triples.

    The file's own rules belong to its app; the rules of every file it
    includes belong to those files' apps.  Upstream lists the ``include:``
    lines at the top of a file, so the included files are expanded first and
    the file's own body last.  That order decides which file wins a domain
    that several of them provide, so it must stay stable.

    A file whose app lives in another group is skipped: that group owns the
    file through its own source, and pulling it in here would move the
    rules into the wrong strategy group.
    """
    entries, children = reader.read(name)
    rules: list[tuple[str, str, str]] = []
    excludes = file_excludes.get(name, ())
    for child in children:
        if file_group.get(child) != group:
            continue
        rules.extend(
            expand_v2fly(child, reader, file_app, file_type, file_excludes, file_group, group)
        )
    for kind, value in entries:
        if any(re.search(pattern, value) for pattern in excludes):
            continue
        rule_type = "DOMAIN" if kind == "full" else file_type.get(name, "DOMAIN-SUFFIX")
        rules.append((rule_type, value, file_app[name]))
    return rules


def load_manifest() -> tuple[dict[str, App], list[Source], dict]:
    """Read the app registry and the source list from the manifest."""
    manifest = json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
    apps = {
        key: App(key=key, group=entry["group"], label=entry["label"], note=entry["note"])
        for key, entry in manifest["apps"].items()
    }
    sources = []
    for entry in manifest["sources"]:
        url = entry.get("url", "")
        if entry["format"] == "v2fly":
            url = f"{manifest['v2fly_base']}/{quote(entry['file'])}"
        sources.append(
            Source(
                id=entry["id"],
                format=entry["format"],
                app=entry["app"],
                url=url,
                type=entry.get("type", "DOMAIN-SUFFIX"),
                file=entry.get("file", ""),
                exclude=tuple(entry.get("exclude", [])),
            )
        )
    return apps, sources, manifest


def apps_by_group(apps: dict[str, App]) -> dict[str, list[App]]:
    """Registry order inside each group; the root app comes first."""
    grouped: dict[str, list[App]] = {}
    for app in apps.values():
        grouped.setdefault(app.group, []).append(app)
    return grouped


def parse_source(text: str) -> dict[tuple[str, str], list[str]]:
    """Split ``source_rules.txt`` into manual rules.

    Manual rules are keyed by ``(group, app)``; an empty app key means the
    rule belongs to the group itself rather than to a single application.
    """
    manual: dict[tuple[str, str], list[str]] = {}
    group: str | None = None
    app = ""
    inside = False
    for raw in text.splitlines():
        line = raw.strip()
        header = re.match(r"^#\s*group:\s*(.+?)\s*$", line)
        if header:
            group = header.group(1)
            app = ""
            inside = False
            continue
        app_header = re.match(r"^#\s*app:\s*(.+?)\s*$", line)
        if app_header:
            app = app_header.group(1)
            if group is None:
                raise ValueError(f"{SOURCE_FILE}: app '{app}' before any '# group:' header")
            manual.setdefault((group, app), [])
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
        if group is None or inside:
            continue
        manual.setdefault((group, app), []).append(line)
    return manual


def rekey_manual(
    manual: dict[tuple[str, str], list[str]],
    apps: dict[str, App],
) -> dict[tuple[str, str], list[str]]:
    """Re-home app rules under the group the registry currently assigns.

    Changing an application's group must not silently drop its manual rules.
    Group-level rules (empty app key) stay where they are.
    """
    result: dict[tuple[str, str], list[str]] = {}
    for (group, app), rules in manual.items():
        target = group
        if app:
            if app not in apps:
                raise ValueError(f"{SOURCE_FILE}: app '{app}' has manual rules but no registry entry")
            target = apps[app].group
        result.setdefault((target, app), []).extend(rules)
    return result


def build_blocks(
    sources: list[Source],
    manifest: dict,
    apps: dict[str, App],
) -> tuple[dict[str, list[tuple[str, str, str]]], list[str], list[str]]:
    """Fetch every source and expand it into the candidate list of its group.

    The candidate list of a group keeps the historical order (source order,
    upstream include order inside a source) so a domain provided by several
    files is always claimed by the same source as before.
    """
    reader = V2flyReader(manifest["v2fly_base"])
    file_source: dict[str, Source] = {}
    for source in sources:
        if source.format == "v2fly":
            reader.read(source.file)
            file_source[source.file] = source

    file_app = {name: source.app for name, source in file_source.items()}
    file_type = {name: source.type for name, source in file_source.items()}
    file_group = {name: apps[source.app].group for name, source in file_source.items()}

    # An exclusion only travels inside one group: a file owned by another
    # group must not inherit the exclusions of an unrelated parent.
    file_excludes = {
        name: set(source.exclude) for name, source in file_source.items()
    }
    changed = True
    while changed:
        changed = False
        for parent, children in reader.children.items():
            for child in children:
                if file_group.get(parent) != file_group.get(child):
                    continue
                merged = file_excludes.get(child, set()) | file_excludes.get(parent, set())
                if merged != file_excludes.get(child, set()):
                    file_excludes[child] = merged
                    changed = True

    notes: list[str] = []
    candidates: dict[str, list[tuple[str, str, str]]] = {}
    for source in sources:
        group = apps[source.app].group
        bucket = candidates.setdefault(group, [])
        if source.format == "v2fly":
            rules = expand_v2fly(
                source.file, reader, file_app, file_type, file_excludes, file_group, group
            )
        else:
            rules = []
            for rule_type, value in normalise_source(source, reader):
                if any(re.search(pattern, value) for pattern in source.exclude):
                    continue
                rules.append((rule_type, value, source.app))
        bucket.extend(rules)
        notes.append(f"{source.id:<34} {len(rules):>5} rules -> {source.app}")

    included = {child for children in reader.children.values() for child in children}
    orphans = sorted(included - set(file_source))
    return candidates, notes, orphans


def dedupe(
    candidates: dict[str, list[tuple[str, str, str]]],
    manual: dict[tuple[str, str], list[str]],
    apps: dict[str, App],
) -> tuple[dict[str, list[str]], list[str]]:
    """Keep the highest-priority rule for every value across all apps.

    A manual rule in any app outranks every upstream rule.  Between groups the
    ``GROUPS`` order decides, inside a group the registry order decides.
    """
    manual_values: set[str] = set()
    for rules in manual.values():
        for rule in rules:
            manual_values.add(rule.split(",", 1)[1].strip().lower())

    blocks: dict[str, list[str]] = {}
    warnings: list[str] = []
    claimed: set[str] = set()
    for group in GROUPS:
        for rule_type, value, app in candidates.get(group.name, []):
            if value in manual_values or value in claimed:
                continue
            claimed.add(value)
            if apps[app].group != group.name:
                warnings.append(
                    f"{value} was claimed by {group.name} but belongs to app {app} "
                    f"({apps[app].group})"
                )
            blocks.setdefault(app, []).append(f"{rule_type},{value}")
    return blocks, warnings


def render_source(
    manual: dict[tuple[str, str], list[str]],
    blocks: dict[str, list[str]],
    apps: dict[str, App],
) -> str:
    """Rebuild ``source_rules.txt`` with the managed blocks replaced."""
    grouped = apps_by_group(apps)
    out: list[str] = []
    for group in GROUPS:
        out.append(f"# group: {group.name}")
        out.extend(manual.get((group.name, ""), []))
        for app in grouped.get(group.name, []):
            rules = blocks.get(app.key, [])
            own = manual.get((group.name, app.key), [])
            if not rules and not own:
                continue
            out.append(f"# app: {app.key}")
            out.extend(own)
            if rules:
                out.append("")
                out.append(BEGIN_MARK)
                out.append(BLOCK_NOTE)
                out.extend(rules)
                out.append(END_MARK)
            out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def adopt_manual(
    manual: dict[tuple[str, str], list[str]],
    candidates: dict[str, list[tuple[str, str, str]]],
) -> dict[tuple[str, str], list[str]]:
    """Drop manual rules that the same app's upstream block already provides.

    Adoption is app-scoped on purpose: a value that only exists in another
    app's upstream list must stay where the user put it, or it would silently
    drift to a different application.
    """
    app_values: dict[str, set[str]] = {}
    for rules in candidates.values():
        for _rule_type, value, app in rules:
            app_values.setdefault(app, set()).add(value.lower())

    result = {}
    for (group, app), rules in manual.items():
        upstream_values = app_values.get(app, set())
        kept = []
        for rule in rules:
            value = rule.split(",", 1)[1].strip().lower()
            if value in upstream_values:
                continue
            kept.append(rule)
        result[(group, app)] = kept
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="report drift without writing")
    parser.add_argument("--adopt", action="store_true", help="drop manual rules covered by upstream")
    parser.add_argument("--summary", action="store_true", help="print per-source counts only")
    args = parser.parse_args()

    apps, sources, manifest = load_manifest()
    for source in sources:
        if source.app not in apps:
            print(f"ERROR: source {source.id} targets unknown app {source.app}", file=sys.stderr)
            return 1
    for app in apps.values():
        if app.group not in GROUP_BY_NAME:
            print(f"ERROR: app {app.key} targets unknown group {app.group}", file=sys.stderr)
            return 1

    text = SOURCE_FILE.read_text(encoding="utf-8")
    manual = parse_source(text)
    manual = rekey_manual(manual, apps)
    candidates, notes, orphans = build_blocks(sources, manifest, apps)
    if orphans:
        print("ERROR: these upstream files are included but not registered:", file=sys.stderr)
        for name in orphans:
            print(f"       {name}", file=sys.stderr)
        print("       add them to py/upstream_sources.json", file=sys.stderr)
        return 1

    if args.summary:
        print("\n".join(notes))
        return 0

    if args.adopt:
        manual = adopt_manual(manual, candidates)

    blocks, warnings = dedupe(candidates, manual, apps)
    for warning in warnings:
        print(f"WARNING: {warning}", file=sys.stderr)

    new_text = render_source(manual, blocks, apps)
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
    print(f"\n{total} upstream rules across {len(apps)} apps.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

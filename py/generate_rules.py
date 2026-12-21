#!/usr/bin/env python3
"""Generate the Clash YAML and Surge LIST rule providers from source_rules.txt.

``source_rules.txt`` is the single source of truth: one rule per line
(``TYPE,DOMAIN`` / ``TYPE,CIDR``) grouped by ``# group:`` headers.  This
script renders one Clash rule-provider YAML file and one Surge rule-set LIST
file per group for the domain rules, plus a second pair per group that owns
IP rules (domain rules and IP/CIDR rules never share a file).

The same source also carries an application level: an ``# app:`` header
inside a group marks the rules of one application.  Every application gets
its own pair of rule files under ``clash/ruleset/apps/`` and
``surge/ruleset/apps/``, so a single application can be routed on its own
without touching the rest of the group.

Rule lines carry no policy.  The policy is assigned where the set is
referenced (``RULE-SET,name,POLICY`` in the main config), which is the format
Mihomo's ``behavior: classical`` and Surge's ``RULE-SET`` expect.

Usage:
    python py/generate_rules.py            # regenerate every rule file
    python py/generate_rules.py --check    # verify files are in sync (CI)
    python py/generate_rules.py --mrs      # also emit .mrs via mihomo
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


SOURCE_FILE = Path("source_rules.txt")
MANIFEST_FILE = Path("py") / "upstream_sources.json"
CLASH_DIR = Path("clash") / "ruleset"
SURGE_DIR = Path("surge") / "ruleset"
CLASH_APP_DIR = CLASH_DIR / "apps"
SURGE_APP_DIR = SURGE_DIR / "apps"
CLASH_MAIN = Path("clash") / "main-config.yaml"
SURGE_MAIN = Path("surge") / "main-config.conf"
CLASH_APP_PROVIDERS = Path("clash") / "app-providers.yaml"
SURGE_APP_RULESETS = Path("surge") / "app-rulesets.conf"
README_FILE = Path("README.md")
RAW_BASE = "https://raw.githubusercontent.com/zhoujunlei1/clash_rules_20261221/main"

DOMAIN_TYPES = {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "DOMAIN-REGEX"}
IP_TYPES = {"IP-CIDR", "IP-CIDR6", "SRC-IP-CIDR"}
PORT_TYPES = {"SRC-PORT", "DST-PORT"}
SUPPORTED_TYPES = DOMAIN_TYPES | IP_TYPES | PORT_TYPES
APP_KEY_PATTERN = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


@dataclass(frozen=True)
class Group:
    """One rule group and everything needed to render its two output files."""

    name: str          # group name in source_rules.txt
    label: str         # short Chinese name used in the README table
    clash: str         # clash/ruleset/<clash>.yaml
    surge: str         # surge/ruleset/<surge>.list
    policy: str        # policy applied at the RULE-SET reference
    title: str         # first header line
    subtitle: str      # second header line

    @property
    def clash_ip(self) -> str:
        """Name of the Clash file holding this group's IP/CIDR rules."""
        return f"{self.clash}-ip"

    @property
    def surge_ip(self) -> str:
        """Name of the Surge file holding this group's IP/CIDR rules."""
        return f"{self.surge}-IP"

@dataclass(frozen=True)
class App:
    """One application inside a group."""

    key: str          # stable key, also the stem of the rule file names
    group: str        # owning group
    label: str        # display name
    note: str         # one-line description


@dataclass(frozen=True)
class AppBlock:
    """One application as it appears in ``source_rules.txt``."""

    app: App
    rules: tuple[str, ...]


# Order is the priority order used by the main configs.
GROUPS: tuple[Group, ...] = (
    Group("LAN", "内网", "lan", "LAN", "DIRECT",
          "内网/保留地址，直连", "内网与保留地址直连"),
    Group("AdBlock", "广告拦截", "adblock", "AdBlock", "AdBlock",
          "广告与追踪域名，走拦截组", "广告与追踪域名，走拦截策略（reject/AdBlock）"),
    Group("CN-Finance", "国内金融", "cn-finance", "CN-Finance", "DIRECT",
          "国内银行/支付/券商/征信，直连", "国内银行、支付、券商、征信等金融域名直连"),
    Group("Finance", "境外金融", "finance", "Finance", "Finance-Bank",
          "境外银行与金融服务", "境外银行、汇款、券商、支付与 KYC 服务"),
    Group("Crypto", "加密/U 卡", "crypto", "Crypto", "Crypto-UCard",
          "交易所/U 卡/钱包/链上浏览器", "加密交易所、U 卡、钱包、行情与区块浏览器"),
    Group("AI", "AI", "ai", "AI", "AI",
          "AI 服务", "AI 模型、对话、编程与生成类服务"),
    Group("CN-AI", "国内 AI", "cn-ai", "CN-AI", "DIRECT",
          "国内 AI 服务，直连", "国内大模型、AI 编程与应用平台，直连不代理"),
    Group("CN-Direct", "直连例外", "cn-direct", "CN-Direct", "DIRECT",
          "国内直连例外，优先于同名海外组", "需要直连的国内 CDN、更新服务与中国版站点（Google 中国、Steam 中国、Windows 更新）"),
    Group("Dev", "开发", "dev", "Dev", "Dev",
          "开发者平台与工具", "GitHub、GitLab、包管理、Docker、Cloudflare/Vercel 等"),
    Group("Streaming", "流媒体", "streaming", "Streaming", "Streaming",
          "流媒体与短视频", "YouTube、Netflix、Disney+、Spotify、Twitch、TikTok"),
    Group("Google", "Google", "google", "Google", "Google-Dev",
          "Google 通用服务", "Google 全家桶（不含 AI 与 YouTube 专用域名）"),
    Group("Gaming", "游戏平台", "gaming", "Gaming", "Gaming",
          "游戏平台", "Steam、Epic、Xbox、PlayStation、Nintendo、Riot、暴雪、育碧、EA 等"),
    Group("X-Telegram", "X/Telegram", "x-telegram", "X-Telegram", "X-Telegram",
          "X/Twitter 与 Telegram", "X/Twitter 与 Telegram（含官方 IP 段）"),
    Group("Social", "社交平台", "social", "Social", "Social",
          "社交平台", "Facebook、Instagram、WhatsApp、Threads、Discord、Reddit"),
    Group("Apple", "Apple", "apple", "Apple", "Apple",
          "Apple 服务", "Apple 全家桶（含 17.0.0.0/8）"),
    Group("Microsoft", "Microsoft", "microsoft", "Microsoft", "DIRECT",
          "微软服务，直连", "Microsoft 365、OneDrive、Teams、Outlook、SharePoint、Azure"),
    Group("CN-ByteDance", "字节系", "cn-bytedance", "CN-ByteDance", "DIRECT",
          "字节系直连", "抖音/今日头条/西瓜/火山等字节国内域名直连"),
    Group("CN-Tencent", "腾讯系", "cn-tencent", "CN-Tencent", "DIRECT",
          "腾讯系直连", "QQ/微信/腾讯云/腾讯视频直播/音乐等直连"),
    Group("CN-Alibaba", "阿里系", "cn-alibaba", "CN-Alibaba", "DIRECT",
          "阿里系直连", "淘宝/阿里云/CDN/钉钉/飞书/夸克/网盘等直连"),
    Group("CN-Other", "其他国内", "cn-other", "CN-Other", "DIRECT",
          "其他国内常用直连", "小红书/B站/快手/电商/出行/政务/云盘/IoT 等直连"),
)

GROUP_BY_NAME = {group.name: group for group in GROUPS}


def load_app_registry(root: Path) -> dict[str, App]:
    """Read the application registry from ``py/upstream_sources.json``."""
    manifest = json.loads((root / MANIFEST_FILE).read_text(encoding="utf-8"))
    return {
        key: App(key=key, group=entry["group"], label=entry["label"], note=entry.get("note", ""))
        for key, entry in manifest.get("apps", {}).items()
    }


def parse_source(path: Path, registry: dict[str, App] | None = None) -> tuple[dict[str, list[str]], list[AppBlock]]:
    """Parse source_rules.txt into the group rules and the application blocks.

    A ``# group:`` header opens a group; an ``# app:`` header opens an
    application inside that group.  The rules of a group are the rules that
    follow its header plus the rules of every application it contains, so
    the group files stay a superset of the application files.
    """
    if registry is None:
        registry = load_app_registry(path.parent.parent)
    groups: dict[str, list[str]] = {}
    blocks: list[AppBlock] = []
    pending: list[list[str]] = []
    current: str | None = None
    app: App | None = None
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        header = re.match(r"^#\s*group:\s*(.+?)\s*$", line)
        if header:
            current = header.group(1)
            if current not in GROUP_BY_NAME:
                raise ValueError(f"{path}:{number}: unknown group: {current}")
            groups.setdefault(current, [])
            app = None
            continue
        app_header = re.match(r"^#\s*app:\s*(.+?)\s*$", line)
        if app_header:
            key = app_header.group(1)
            if current is None:
                raise ValueError(f"{path}:{number}: app '{key}' before any '# group:' header")
            app = registry.get(key)
            if app is None:
                raise ValueError(f"{path}:{number}: unknown app: {key}")
            if app.group != current:
                raise ValueError(
                    f"{path}:{number}: app '{key}' belongs to group '{app.group}', "
                    f"but the source file puts it in '{current}'"
                )
            blocks.append(AppBlock(app=app, rules=()))
            pending.append([])
            continue
        if line.startswith("#"):
            continue
        if current is None:
            raise ValueError(f"{path}:{number}: rule before any '# group:' header")
        groups[current].append(line)
        if app is not None:
            pending[-1].append(line)
    return groups, [
        AppBlock(app=block.app, rules=tuple(rules)) for block, rules in zip(blocks, pending)
    ]


def validate_rule(group: str, rule: str) -> None:
    """Reject malformed rules early so broken input never reaches a rule file."""
    parts = [part.strip() for part in rule.split(",")]
    if len(parts) != 2:
        raise ValueError(f"{group}: expected 'TYPE,VALUE', got: {rule}")
    rule_type, value = parts
    if rule_type not in SUPPORTED_TYPES:
        raise ValueError(f"{group}: unsupported rule type: {rule_type}")
    if rule_type in IP_TYPES:
        try:
            network = ipaddress.ip_network(value, strict=False)
        except ValueError as exc:
            raise ValueError(f"{group}: invalid CIDR: {value}") from exc
        expected = "IP-CIDR6" if network.version == 6 else "IP-CIDR"
        if rule_type in {"IP-CIDR", "IP-CIDR6"} and rule_type != expected:
            raise ValueError(f"{group}: {value} must use {expected}, not {rule_type}")


def split_rules(rules: list[str]) -> tuple[list[str], list[str]]:
    """Split a group's rules into (domain rules, IP/CIDR rules).

    Domain rules and IP rules live in separate files so a consumer can point
    a pure-IP ruleset at the network file without dragging in domain rules
    (and vice versa).  Port rules are network rules too, so they ride along
    with the IP bucket.
    """
    domains: list[str] = []
    ips: list[str] = []
    for rule in rules:
        rule_type = rule.split(",", 1)[0].strip()
        if rule_type in DOMAIN_TYPES:
            domains.append(rule)
        else:
            ips.append(rule)
    return domains, ips


def render_clash(group: Group, rules: list[str], kind: str) -> str:
    if kind == "domain":
        lines = [
            f"# {group.title}",
            f"# {group.subtitle}",
            f"# 来源：整理自用户原始规则（{len(rules)} 条）",
            "",
            "payload:",
        ]
    else:
        lines = [
            f"# {group.title} · IP 网段",
            f"# {group.subtitle}",
            f"# 来源：整理自用户原始规则（{len(rules)} 条 IP/CIDR 规则）",
            "",
            "payload:",
        ]
    for rule in rules:
        lines.append(f"  - '{rule}'")
    return "\n".join(lines) + "\n"


def render_surge(group: Group, rules: list[str], kind: str) -> str:
    if kind == "domain":
        lines = [
            f"# {group.title}",
            f"# {group.subtitle}",
            f"# 共 {len(rules)} 条",
        ]
    else:
        lines = [
            f"# {group.title} · IP 网段",
            f"# {group.subtitle}",
            f"# 共 {len(rules)} 条 IP/CIDR 规则",
        ]
    lines.extend(rules)
    return "\n".join(lines) + "\n"


def render_clash_app(app: App, rules: list[str], kind: str) -> str:
    """Render one application rule file for Clash."""
    group = GROUP_BY_NAME[app.group]
    if kind == "domain":
        lines = [
            f"# {app.label}",
            f"# {group.label} · {app.note}",
            f"# 共 {len(rules)} 条",
            "",
            "payload:",
        ]
    else:
        lines = [
            f"# {app.label} · IP 网段",
            f"# {group.label} · {app.note}",
            f"# 共 {len(rules)} 条 IP/CIDR 规则",
            "",
            "payload:",
        ]
    for rule in rules:
        lines.append(f"  - '{rule}'")
    return "\n".join(lines) + "\n"


def render_surge_app(app: App, rules: list[str], kind: str) -> str:
    """Render one application rule file for Surge."""
    group = GROUP_BY_NAME[app.group]
    if kind == "domain":
        lines = [
            f"# {app.label}",
            f"# {group.label} · {app.note}",
            f"# 共 {len(rules)} 条",
        ]
    else:
        lines = [
            f"# {app.label} · IP 网段",
            f"# {group.label} · {app.note}",
            f"# 共 {len(rules)} 条 IP/CIDR 规则",
        ]
    lines.extend(rules)
    return "\n".join(lines) + "\n"


def render_clash_app_providers(blocks: list[AppBlock]) -> str:
    """Render the Clash rule-provider template for the application files."""
    lines = [
        "# ============================================================",
        "# 按应用拆分的 rule-provider 模板",
        "# 把需要的条目复制到主配置的 rule-providers: 段，",
        "# 再用 RULE-SET,app-<key>,<策略> 引用。",
        "# ============================================================",
        "",
        "rule-providers:",
    ]
    for block in blocks:
        app = block.app
        group = GROUP_BY_NAME[app.group]
        lines.append(f"  # {group.label} · {app.label}")
        lines.append(f"  app-{app.key}:")
        lines.append("    type: http")
        lines.append("    behavior: classical")
        lines.append("    format: yaml")
        lines.append(f"    url: {RAW_BASE}/clash/ruleset/apps/{app.key}.yaml")
        lines.append(f"    path: ./ruleset/apps/{app.key}.yaml")
        if split_rules(list(block.rules))[1]:
            lines.append(f"  app-{app.key}-ip:")
            lines.append("    type: http")
            lines.append("    behavior: classical")
            lines.append("    format: yaml")
            lines.append(f"    url: {RAW_BASE}/clash/ruleset/apps/{app.key}-ip.yaml")
            lines.append(f"    path: ./ruleset/apps/{app.key}-ip.yaml")
    return "\n".join(lines) + "\n"


def render_surge_app_rulesets(blocks: list[AppBlock]) -> str:
    """Render the Surge RULE-SET template for the application files."""
    lines = [
        "# ============================================================",
        "# 按应用拆分的 RULE-SET 模板",
        "# 把需要的行复制到主配置的 [Rule] 段，路径相对于本目录。",
        "# ============================================================",
        "",
        "[Rule]",
    ]
    for block in blocks:
        app = block.app
        group = GROUP_BY_NAME[app.group]
        lines.append(f"# {group.label} · {app.label}")
        lines.append(f"RULE-SET, ruleset/apps/{app.key}.list, {group.policy}")
        if split_rules(list(block.rules))[1]:
            lines.append(f"RULE-SET, ruleset/apps/{app.key}-IP.list, {group.policy}")
    return "\n".join(lines) + "\n"


def expected_outputs(
    root: Path,
    groups: dict[str, list[str]],
    blocks: list[AppBlock],
) -> dict[Path, str]:
    """Render every rule file: one domain pair per group, one IP pair on top,
    plus one domain pair per application and the two provider templates."""
    outputs: dict[Path, str] = {}
    for group in GROUPS:
        rules = groups.get(group.name)
        if rules is None:
            raise ValueError(f"group missing from source: {group.name}")
        domains, ips = split_rules(rules)
        outputs[CLASH_DIR / f"{group.clash}.yaml"] = render_clash(group, domains, "domain")
        outputs[SURGE_DIR / f"{group.surge}.list"] = render_surge(group, domains, "domain")
        if ips:
            outputs[CLASH_DIR / f"{group.clash_ip}.yaml"] = render_clash(group, ips, "ip")
            outputs[SURGE_DIR / f"{group.surge_ip}.list"] = render_surge(group, ips, "ip")
    for block in blocks:
        app = block.app
        domains, ips = split_rules(list(block.rules))
        if not domains and not ips:
            continue
        outputs[CLASH_APP_DIR / f"{app.key}.yaml"] = render_clash_app(app, domains, "domain")
        outputs[SURGE_APP_DIR / f"{app.key}.list"] = render_surge_app(app, domains, "domain")
        if ips:
            outputs[CLASH_APP_DIR / f"{app.key}-ip.yaml"] = render_clash_app(app, ips, "ip")
            outputs[SURGE_APP_DIR / f"{app.key}-IP.list"] = render_surge_app(app, ips, "ip")
    outputs[CLASH_APP_PROVIDERS] = render_clash_app_providers(blocks)
    outputs[SURGE_APP_RULESETS] = render_surge_app_rulesets(blocks)
    return outputs


def groups_with_ips(groups: dict[str, list[str]]) -> list[Group]:
    """Groups that own at least one IP/CIDR rule and therefore need IP files."""
    return [group for group in GROUPS if split_rules(groups.get(group.name, []))[1]]


def find_orphans(root: Path, outputs: dict[Path, str]) -> list[Path]:
    """Rule files left over from a renamed or removed group."""
    expected = {root / relative for relative in outputs}
    orphans: list[Path] = []
    for directory, pattern in ((CLASH_DIR, "*.yaml"), (SURGE_DIR, "*.list"),
                               (CLASH_APP_DIR, "*.yaml"), (SURGE_APP_DIR, "*.list")):
        for path in sorted((root / directory).glob(pattern)):
            if path not in expected:
                orphans.append(path)
    return orphans


def check_main_configs(root: Path, groups: dict[str, list[str]]) -> list[str]:
    """Verify both main configs reference every group with the expected policy."""
    failures: list[str] = []
    ip_groups = {group.name for group in groups_with_ips(groups)}

    clash_main = (root / CLASH_MAIN).read_text(encoding="utf-8")
    clash_rules = dict(re.findall(r"^\s*-\s*RULE-SET,([a-z0-9-]+),([A-Za-z-]+)\s*$", clash_main, re.MULTILINE))
    clash_paths = {
        name: name
        for name in re.findall(r"^\s*path:\s*\./ruleset/([a-z0-9-]+)\.yaml\s*$", clash_main, re.MULTILINE)
    }
    for group in GROUPS:
        if clash_rules.get(group.clash) != group.policy:
            failures.append(
                f"{CLASH_MAIN}: RULE-SET,{group.clash} expects {group.policy}, "
                f"found {clash_rules.get(group.clash, 'nothing')}"
            )
        if clash_paths.get(group.clash) != group.clash:
            failures.append(f"{CLASH_MAIN}: rule-provider path mismatch for {group.clash}")
        if group.name in ip_groups:
            if clash_rules.get(group.clash_ip) != group.policy:
                failures.append(
                    f"{CLASH_MAIN}: RULE-SET,{group.clash_ip} expects {group.policy}, "
                    f"found {clash_rules.get(group.clash_ip, 'nothing')}"
                )
            if clash_paths.get(group.clash_ip) != group.clash_ip:
                failures.append(f"{CLASH_MAIN}: rule-provider path mismatch for {group.clash_ip}")
        else:
            if group.clash_ip in clash_rules:
                failures.append(
                    f"{CLASH_MAIN}: RULE-SET,{group.clash_ip} is referenced but "
                    f"{group.name} has no IP rules"
                )
            if group.clash_ip in clash_paths:
                failures.append(
                    f"{CLASH_MAIN}: rule-provider {group.clash_ip} is declared but "
                    f"{group.name} has no IP rules"
                )
    for name in clash_rules:
        if name not in {group.clash for group in GROUPS} | {group.clash_ip for group in GROUPS}:
            failures.append(f"{CLASH_MAIN}: RULE-SET references unknown provider: {name}")
    failures.extend(check_rule_order(clash_main, "clash"))
    failures.extend(check_clash_policies(clash_main))

    surge_main = (root / SURGE_MAIN).read_text(encoding="utf-8")
    surge_rules = dict(
        re.findall(r"^RULE-SET,\s*ruleset/([A-Za-z-]+)\.list,\s*([A-Za-z-]+)\s*$", surge_main, re.MULTILINE)
    )
    for group in GROUPS:
        if surge_rules.get(group.surge) != group.policy:
            failures.append(
                f"{SURGE_MAIN}: RULE-SET ruleset/{group.surge}.list expects {group.policy}, "
                f"found {surge_rules.get(group.surge, 'nothing')}"
            )
        if group.name in ip_groups:
            if surge_rules.get(group.surge_ip) != group.policy:
                failures.append(
                    f"{SURGE_MAIN}: RULE-SET ruleset/{group.surge_ip}.list expects {group.policy}, "
                    f"found {surge_rules.get(group.surge_ip, 'nothing')}"
                )
        elif group.surge_ip in surge_rules:
            failures.append(
                f"{SURGE_MAIN}: RULE-SET ruleset/{group.surge_ip}.list is referenced but "
                f"{group.name} has no IP rules"
            )
    for name in surge_rules:
        if name not in {group.surge for group in GROUPS} | {group.surge_ip for group in GROUPS}:
            failures.append(f"{SURGE_MAIN}: RULE-SET references unknown set: {name}")
    failures.extend(check_rule_order(surge_main, "surge"))
    failures.extend(check_surge_policies(surge_main))

    return failures


def check_app_layer(
    groups: dict[str, list[str]],
    blocks: list[AppBlock],
    registry: dict[str, App],
) -> list[str]:
    """The application blocks must partition the rules of their group.

    A group that owns applications may not keep a rule outside of them,
    otherwise that rule would only exist in the group file and would be
    missing from every application file.
    """
    failures: list[str] = []
    owners: dict[str, str] = {}
    per_group: dict[str, list[str]] = {}
    for block in blocks:
        app = block.app
        if not APP_KEY_PATTERN.match(app.key):
            failures.append(f"app key '{app.key}' is not a usable file name")
        if app.key in owners:
            failures.append(
                f"app '{app.key}' appears in both '{owners[app.key]}' and '{app.group}'"
            )
        owners[app.key] = app.group
        per_group.setdefault(app.group, []).extend(block.rules)

    registry_groups = {app.group for app in registry.values()}
    for group in GROUPS:
        rules = groups.get(group.name, [])
        owned = per_group.get(group.name)
        if owned is None:
            if group.name in registry_groups:
                failures.append(
                    f"{group.name}: the registry declares applications but the source file has none"
                )
            continue
        if owned != rules:
            only_group = [rule for rule in rules if rule not in owned]
            only_app = [rule for rule in owned if rule not in rules]
            detail = []
            if only_group:
                detail.append(f"only in the group: {only_group[:3]}")
            if only_app:
                detail.append(f"only in the applications: {only_app[:3]}")
            failures.append(
                f"{group.name}: the application rules do not match the group rules"
                + (" (" + "; ".join(detail) + ")" if detail else "")
            )
    return failures


def find_apps_without_rules(blocks: list[AppBlock], registry: dict[str, App]) -> list[str]:
    """Registered applications that own no rule at all (nothing to render)."""
    present = {block.app.key for block in blocks}
    return [key for key in registry if key not in present]


BUILTIN_POLICIES = {"DIRECT", "REJECT", "PASS", "COMPATIBLE", "GLOBAL"}


def check_clash_policies(clash_main: str) -> list[str]:
    """Every policy used by ``rules:`` needs a proxy-group of the same name."""
    failures: list[str] = []
    used = {
        match.group(1)
        for match in re.finditer(r"^\s*-\s*RULE-SET,[a-z0-9-]+,([A-Za-z-]+)\s*$", clash_main, re.MULTILINE)
    }
    used.update(
        match.group(1)
        for match in re.finditer(r"^\s*-\s*(?:MATCH|FINAL),\s*(\S+)\s*$", clash_main, re.MULTILINE)
    )
    declared = {
        match.group(1)
        for match in re.finditer(r"^#\s+-\s+name:\s*(\S+)\s*$", clash_main, re.MULTILINE)
    }
    for policy in sorted(used - BUILTIN_POLICIES):
        if policy not in declared:
            failures.append(f"{CLASH_MAIN}: policy {policy} has no proxy-group")
    return failures


def check_surge_policies(surge_main: str) -> list[str]:
    """Every policy used by ``[Rule]`` needs a proxy group of the same name."""
    failures: list[str] = []
    used = {
        match.group(1)
        for match in re.finditer(r"^RULE-SET,\s*ruleset/[A-Za-z-]+\.list,\s*([A-Za-z-]+)\s*$", surge_main, re.MULTILINE)
    }
    used.update(
        match.group(1)
        for match in re.finditer(r"^(?:FINAL|MATCH),\s*(\S+)\s*$", surge_main, re.MULTILINE)
    )
    declared = {
        match.group(1)
        for match in re.finditer(r"^([A-Za-z-]+)\s*=\s*select,", surge_main, re.MULTILINE)
    }
    for policy in sorted(used - BUILTIN_POLICIES):
        if policy not in declared:
            failures.append(f"{SURGE_MAIN}: policy {policy} has no proxy group")
    return failures


# Cross-group shadowing that is intentional. Keyed by "<group> <TYPE>,<value>".
# Anything not listed here is treated as a bug: it usually means an upstream
# suffix is too broad (see the akadns.net case).
SHADOW_ALLOWED: dict[str, str] = {
    "Google DOMAIN,www.recaptcha.net": "recaptcha.net 是国内可用的验证码镜像，直连更稳",
    "Google DOMAIN,beacons.gcp.gvt2.com": "gvt2.com 是 YouTube 信标域，Streaming 组更大",
    "Google DOMAIN,beacons.gvt2.com": "gvt2.com 是 YouTube 信标域，Streaming 组更大",
    "Google DOMAIN,beacons2.gvt2.com": "gvt2.com 是 YouTube 信标域，Streaming 组更大",
    "Google DOMAIN,beacons3.gvt2.com": "gvt2.com 是 YouTube 信标域，Streaming 组更大",
    "Google DOMAIN,redirector.c.youtubeeducation.com": "YouTube 教育域归 Streaming 更合适",
    "Gaming DOMAIN,alibaba.cdn.steampipe.steamcontent.com": "Steam 中国 CDN 直连是本次修复目标",
    "Social DOMAIN,discord-attachments-uploads-prd.storage.googleapis.com": "googleapis.com 过宽，无法只为 Discord 收窄",
    "Microsoft DOMAIN-SUFFIX,download.windowsupdate.com": "两边都是 DIRECT，仅分组归属不同",
    "Microsoft DOMAIN,ctldl.windowsupdate.com": "两边都是 DIRECT，仅分组归属不同",
}


def check_dead_rules(groups: dict[str, list[str]]) -> list[str]:
    """Rules shadowed by a higher-priority group's domain suffix.

    A ``DOMAIN``/``DOMAIN-SUFFIX`` rule is unreachable once an earlier group
    already matches the same name or one of its parents. This catches the
    cases where a broad upstream suffix (for example ``akadns.net``) swallows
    rules that belong to another application.
    """
    failures: list[str] = []
    suffix_owner: dict[str, str] = {}
    domain_owner: dict[str, str] = {}
    for group in GROUPS:
        for rule in groups.get(group.name, []):
            rule_type, value = (part.strip() for part in rule.split(",", 1))
            value = value.lower()
            shadow = None
            if rule_type == "DOMAIN":
                shadow = domain_owner.get(value)
                if shadow is None or shadow.split(" ", 1)[0] == group.name:
                    shadow = None
                    for parent, owner in suffix_owner.items():
                        if owner == group.name:
                            continue
                        if value == parent or value.endswith("." + parent):
                            shadow = f"{owner} DOMAIN-SUFFIX,{parent}"
                            break
            elif rule_type == "DOMAIN-SUFFIX":
                for parent, owner in suffix_owner.items():
                    if owner == group.name:
                        continue
                    if value == parent or value.endswith("." + parent):
                        shadow = f"{owner} DOMAIN-SUFFIX,{parent}"
                        break
            if shadow:
                key = f"{group.name} {rule_type},{value}"
                if key not in SHADOW_ALLOWED:
                    failures.append(
                        f"dead rule: {group.name} {rule_type},{value} is shadowed by {shadow}"
                    )
                continue
            if rule_type == "DOMAIN-SUFFIX":
                suffix_owner.setdefault(value, group.name)
            elif rule_type == "DOMAIN":
                domain_owner.setdefault(value, group.name)
    for key in SHADOW_ALLOWED:
        group_name, rule = key.split(" ", 1)
        rule_type, value = rule.split(",", 1)
        if f"{rule_type},{value}" not in groups.get(group_name, []):
            failures.append(
                f"SHADOW_ALLOWED entry is stale, remove it: {key}"
            )
    return failures


def check_rule_order(main_text: str, flavour: str) -> list[str]:
    """A group's domain rule-set must be matched before its IP rule-set.

    Domain rules short-circuit, so a matching domain never reaches the IP
    rules and never triggers a DNS lookup for the IP comparison.
    """
    failures: list[str] = []
    positions: dict[str, int] = {}
    if flavour == "clash":
        pattern = r"^\s*-\s*RULE-SET,([a-z0-9-]+),"
    else:
        pattern = r"^RULE-SET,\s*ruleset/([A-Za-z-]+)\.list,"
    for match in re.finditer(pattern, main_text, re.MULTILINE):
        positions.setdefault(match.group(1), match.start())
    label = CLASH_MAIN if flavour == "clash" else SURGE_MAIN
    for group in GROUPS:
        domain = group.clash if flavour == "clash" else group.surge
        ip = group.clash_ip if flavour == "clash" else group.surge_ip
        if domain in positions and ip in positions and positions[domain] > positions[ip]:
            failures.append(
                f"{label}: {domain} must come before {ip} so domains match before the IP rules"
            )
    return failures


def render_readme_table(groups: dict[str, list[str]]) -> str:
    """Render the README file-comparison table from the group table."""
    lines = [
        "| # | 分组 | Clash 域名 | Clash IP | Surge 域名 | Surge IP | 域名 | IP | 合计 | 策略 |",
        "|---|------|-----------|----------|-----------|----------|-----:|---:|-----:|------|",
    ]
    for index, group in enumerate(GROUPS, 1):
        domains, ips = split_rules(groups.get(group.name, []))
        clash_ip = f"`{group.clash_ip}.yaml`" if ips else "—"
        surge_ip = f"`{group.surge_ip}.list`" if ips else "—"
        lines.append(
            f"| {index} | {group.label} | `{group.clash}.yaml` | {clash_ip} "
            f"| `{group.surge}.list` | {surge_ip} "
            f"| {len(domains)} | {len(ips)} | {len(domains) + len(ips)} | {group.policy} |"
        )
    return "\n".join(lines)


README_TABLE = re.compile(
    r"\| # \| 分组 \| Clash 域名 \| Clash IP \| Surge 域名 \| Surge IP \| 域名 \| IP \| 合计 \| 策略 \|\n"
    r"\|[-: |]+\|\n"
    r"(?:\|.*\n)*"
)

README_APP_TABLE = re.compile(
    r"\| 应用 \| 所属分组 \| Clash 域名 \| Clash IP \| Surge 域名 \| Surge IP \| 域名 \| IP \| 合计 \|\n"
    r"\|[-: |]+\|\n"
    r"(?:\|.*\n)*"
)


def render_readme_app_table(blocks: list[AppBlock]) -> str:
    """Render the README application table from the application blocks."""
    lines = [
        "| 应用 | 所属分组 | Clash 域名 | Clash IP | Surge 域名 | Surge IP | 域名 | IP | 合计 |",
        "|------|---------|-----------|----------|-----------|----------|-----:|---:|-----:|",
    ]
    for block in blocks:
        app = block.app
        group = GROUP_BY_NAME[app.group]
        domains, ips = split_rules(list(block.rules))
        clash_ip = f"`{app.key}-ip.yaml`" if ips else "—"
        surge_ip = f"`{app.key}-IP.list`" if ips else "—"
        lines.append(
            f"| {app.label} | {group.label} | `{app.key}.yaml` | {clash_ip} "
            f"| `{app.key}.list` | {surge_ip} "
            f"| {len(domains)} | {len(ips)} | {len(domains) + len(ips)} |"
        )
    return "\n".join(lines)


def update_readme_text(text: str, groups: dict[str, list[str]], blocks: list[AppBlock]) -> str:
    """Refresh the generated numbers and the file table in a README."""
    total = sum(len(rules) for rules in groups.values())
    count = len(GROUPS)
    ip_count = len(groups_with_ips(groups))
    group_files = count * 2 + ip_count * 2
    app_count = len([block for block in blocks if block.rules])
    app_ip_count = len([block for block in blocks if split_rules(list(block.rules))[1]])
    app_files = app_count * 2 + app_ip_count * 2
    rule_files = group_files + app_files
    files = rule_files + 2
    text = README_TABLE.sub(render_readme_table(groups) + "\n", text, count=1)
    text = README_APP_TABLE.sub(render_readme_app_table(blocks) + "\n", text, count=1)
    text = re.sub(r"共 \*\*\d+ 个策略组 / \d+ 条规则\*\*",
                  f"共 **{count} 个策略组 / {total} 条规则**", text)
    text = re.sub(r"\*\*\d+ 个应用\*\*", f"**{app_count} 个应用**", text)
    text = re.sub(r"\d+ 个应用规则文件", f"{app_files} 个应用规则文件", text)
    text = re.sub(r"\d+ 个应用规则集", f"{app_count} 个应用规则集", text)
    text = re.sub(r"合计 \d+ 条", f"合计 {total} 条", text)
    text = re.sub(r"\d+ 个策略组 / \d+ 条规则", f"{count} 个策略组 / {total} 条规则", text)
    text = re.sub(r"\d+ 个 Clash 规则集", f"{count} 个 Clash 规则集", text)
    text = re.sub(r"\d+ 个 Surge 规则集", f"{count} 个 Surge 规则集", text)
    text = re.sub(r"\d+ 个 Clash 域名规则集 \+ \d+ 个 Clash IP 规则集",
                  f"{count} 个 Clash 域名规则集 + {ip_count} 个 Clash IP 规则集", text)
    text = re.sub(r"\d+ 个 Surge 域名规则集 \+ \d+ 个 Surge IP 规则集",
                  f"{count} 个 Surge 域名规则集 + {ip_count} 个 Surge IP 规则集", text)
    text = re.sub(r"\d+ 个域名规则文件 \+ \d+ 个 IP 规则文件",
                  f"{count} 个域名规则文件 + {ip_count} 个 IP 规则文件", text)
    text = re.sub(r"\d+ 个域名规则集（`clash/ruleset/\*\.yaml`）和 \d+ 个 Surge 域名规则集"
                  r"（`surge/ruleset/\*\.list`）",
                  f"{count} 个域名规则集（`clash/ruleset/*.yaml`）和 {count} 个 Surge 域名规则集"
                  f"（`surge/ruleset/*.list`）", text)
    text = re.sub(r"重新生成 \d+ 个规则文件", f"重新生成 {rule_files} 个规则文件", text)
    text = re.sub(r"重新生成 \d+ 个文件", f"重新生成 {files} 个文件", text)
    text = re.sub(r"→ \d+ 个规则文件", f"→ {rule_files} 个规则文件", text)
    text = re.sub(r"重新生成 \d+ 个规则集", f"重新生成 {rule_files} 个规则集", text)
    text = re.sub(r"渲染成 \d+ 个 Clash YAML \+ \d+ 个 Surge LIST",
                  f"渲染成 {count} 个 Clash YAML + {count} 个 Surge LIST", text)
    text = re.sub(r"\d+ 个规则文件与 `source_rules\.txt`",
                  f"{rule_files} 个规则文件与 `source_rules.txt`", text)
    return text


def check_readme_counts(root: Path, groups: dict[str, list[str]], blocks: list[AppBlock]) -> list[str]:
    """Keep the README table and the rule counts in sync with the source."""
    failures: list[str] = []
    readme = (root / README_FILE).read_text(encoding="utf-8")
    table = render_readme_table(groups)
    if table not in readme:
        failures.append(f"{README_FILE}: file table does not match the source rules")
    app_table = render_readme_app_table(blocks)
    if app_table not in readme:
        failures.append(f"{README_FILE}: application table does not match the source rules")
    return failures


def build_mrs(root: Path, outputs: dict[Path, str], mihomo: str) -> list[Path]:
    """Convert every Clash provider to .mrs with the mihomo binary."""
    written: list[Path] = []
    for relative in sorted(outputs):
        if relative.suffix != ".yaml" or relative.parent not in (CLASH_DIR, CLASH_APP_DIR):
            continue
        destination = root / relative.with_suffix(".mrs")
        temporary = destination.with_suffix(".mrs.tmp")
        try:
            subprocess.run(
                [mihomo, "convert-ruleset", "classical", "yaml", str(root / relative), str(temporary)],
                check=True,
            )
            os.replace(temporary, destination)
            written.append(destination.relative_to(root))
        finally:
            temporary.unlink(missing_ok=True)
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument("--check", action="store_true", help="verify without writing files")
    parser.add_argument("--mrs", action="store_true", help="also generate .mrs files (needs mihomo)")
    parser.add_argument("--mihomo", default="mihomo", help="mihomo executable used for --mrs")
    args = parser.parse_args()

    root = args.root.resolve()
    registry = load_app_registry(root)
    groups, blocks = parse_source(root / SOURCE_FILE, registry)

    for group in GROUPS:
        for rule in groups.get(group.name, []):
            validate_rule(group.name, rule)
        seen: set[str] = set()
        for rule in groups.get(group.name, []):
            value = rule.split(",", 1)[1].strip().lower()
            if value in seen:
                raise ValueError(f"{group.name}: duplicate rule value: {rule}")
            seen.add(value)

    outputs = expected_outputs(root, groups, blocks)
    failures: list[str] = []
    for key in find_apps_without_rules(blocks, registry):
        print(f"WARNING: app '{key}' is registered but owns no rule", file=sys.stderr)

    if args.check:
        for relative, expected in outputs.items():
            destination = root / relative
            if not destination.exists():
                failures.append(f"missing generated file: {relative}")
            elif destination.read_text(encoding="utf-8") != expected:
                failures.append(f"stale generated file: {relative}")
        for orphan in find_orphans(root, outputs):
            failures.append(f"orphaned generated file: {orphan.relative_to(root)}")
        failures.extend(check_app_layer(groups, blocks, registry))
        failures.extend(check_main_configs(root, groups))
        failures.extend(check_dead_rules(groups))
        failures.extend(check_readme_counts(root, groups, blocks))
        if failures:
            for failure in failures:
                print(f"ERROR: {failure}")
            return 1
        print(f"All {len(outputs)} generated files are up to date.")
        return 0

    for relative, content in outputs.items():
        destination = root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8", newline="\n")

    for orphan in find_orphans(root, outputs):
        orphan.unlink()
        print(f"Removed orphaned rule file: {orphan.relative_to(root)}")

    for readme in (root / README_FILE, root / "py" / "README.md"):
        if readme.exists():
            updated = update_readme_text(readme.read_text(encoding="utf-8"), groups, blocks)
            if updated != readme.read_text(encoding="utf-8"):
                readme.write_text(updated, encoding="utf-8", newline="\n")

    message = f"Generated {len(outputs)} files."
    if args.mrs:
        mihomo = shutil.which(args.mihomo)
        if not mihomo:
            print(f"ERROR: {args.mihomo} not found in PATH; cannot build .mrs files.", file=sys.stderr)
            return 1
        written = build_mrs(root, outputs, mihomo)
        message += f" Built {len(written)} .mrs files."

    print(message)
    for group in GROUPS:
        domains, ips = split_rules(groups[group.name])
        print(f"  {group.name:<14} {len(domains):>4} domains  {len(ips):>3} ips  "
              f"clash/ruleset/{group.clash}.yaml  surge/ruleset/{group.surge}.list")
    print(f"  {len(blocks)} applications  clash/ruleset/apps/*.yaml  surge/ruleset/apps/*.list")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

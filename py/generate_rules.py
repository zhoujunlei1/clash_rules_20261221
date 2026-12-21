#!/usr/bin/env python3
"""Generate the Clash YAML and Surge LIST rule providers from source_rules.txt.

``source_rules.txt`` is the single source of truth: one rule per line
(``TYPE,DOMAIN`` / ``TYPE,CIDR``) grouped by ``# group:`` headers.  This
script renders 16 Clash rule-provider YAML files and 16 Surge rule-set LIST
files from it.

Rule lines carry no policy.  The policy is assigned where the set is
referenced (``RULE-SET,name,POLICY`` in the main config), which is the format
Mihomo's ``behavior: classical`` and Surge's ``RULE-SET`` expect.

Usage:
    python py/generate_rules.py            # regenerate the 32 rule files
    python py/generate_rules.py --check    # verify files are in sync (CI)
    python py/generate_rules.py --mrs      # also emit .mrs via mihomo
"""

from __future__ import annotations

import argparse
import ipaddress
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


SOURCE_FILE = Path("source_rules.txt")
CLASH_DIR = Path("clash") / "ruleset"
SURGE_DIR = Path("surge") / "ruleset"
CLASH_MAIN = Path("clash") / "main-config.yaml"
SURGE_MAIN = Path("surge") / "main-config.conf"
README_FILE = Path("README.md")

DOMAIN_TYPES = {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD", "DOMAIN-REGEX"}
IP_TYPES = {"IP-CIDR", "IP-CIDR6", "SRC-IP-CIDR"}
PORT_TYPES = {"SRC-PORT", "DST-PORT"}
SUPPORTED_TYPES = DOMAIN_TYPES | IP_TYPES | PORT_TYPES


@dataclass(frozen=True)
class Group:
    """One rule group and everything needed to render its two output files."""

    name: str          # group name in source_rules.txt
    clash: str         # clash/ruleset/<clash>.yaml
    surge: str         # surge/ruleset/<surge>.list
    policy: str        # policy applied at the RULE-SET reference
    title: str         # first header line
    subtitle: str      # second header line


# Order is the priority order used by the main configs.
GROUPS: tuple[Group, ...] = (
    Group("LAN", "lan", "LAN", "DIRECT",
          "内网/保留地址，直连", "内网与保留地址直连"),
    Group("AdBlock", "adblock", "AdBlock", "AdBlock",
          "广告与追踪域名，走拦截组", "广告与追踪域名，走拦截策略（reject/AdBlock）"),
    Group("CN-Finance", "cn-finance", "CN-Finance", "DIRECT",
          "国内银行/支付/券商/征信，直连", "国内银行、支付、券商、征信等金融域名直连"),
    Group("Finance", "finance", "Finance", "Finance-Bank",
          "境外银行与金融服务", "境外银行、汇款、券商、支付与 KYC 服务"),
    Group("Crypto", "crypto", "Crypto", "Crypto-UCard",
          "交易所/U 卡/钱包/链上浏览器", "加密交易所、U 卡、钱包、行情与区块浏览器"),
    Group("AI", "ai", "AI", "AI",
          "AI 服务", "AI 模型、对话、编程与生成类服务"),
    Group("CN-AI", "cn-ai", "CN-AI", "DIRECT",
          "国内 AI 服务，直连", "国内大模型、AI 编程与应用平台，直连不代理"),
    Group("Dev", "dev", "Dev", "Dev",
          "开发者平台与工具", "GitHub、包管理、Docker、Cloudflare/Vercel、Discord 等"),
    Group("Google", "google", "Google", "Google-Dev",
          "Google 通用服务", "Google 通用服务（非 AI、非 YouTube 专用域名）"),
    Group("Streaming", "streaming", "Streaming", "Streaming",
          "流媒体与短视频", "YouTube、Netflix、Twitch、TikTok、Spotify"),
    Group("X-Telegram", "x-telegram", "X-Telegram", "X-Telegram",
          "X/Twitter 与 Telegram", "X/Twitter 与 Telegram（含官方 IP 段）"),
    Group("Meta", "meta", "Meta", "Meta",
          "Meta 系社交", "Facebook、Instagram、WhatsApp、Threads"),
    Group("Apple", "apple", "Apple", "Apple",
          "Apple 服务", "Apple 全家桶（含 17.0.0.0/8）"),
    Group("CN-ByteDance", "cn-bytedance", "CN-ByteDance", "DIRECT",
          "字节系直连", "抖音/今日头条/西瓜/火山等字节国内域名直连"),
    Group("CN-Tencent", "cn-tencent", "CN-Tencent", "DIRECT",
          "腾讯系直连", "QQ/微信/腾讯云/腾讯视频直播/音乐等直连"),
    Group("CN-Alibaba", "cn-alibaba", "CN-Alibaba", "DIRECT",
          "阿里系直连", "淘宝/阿里云/CDN/钉钉/飞书/夸克/网盘等直连"),
    Group("CN-Other", "cn-other", "CN-Other", "DIRECT",
          "其他国内常用直连", "小红书/B站/快手/电商/出行/政务/云盘/IoT 等直连"),
)

GROUP_BY_NAME = {group.name: group for group in GROUPS}


def parse_source(path: Path) -> dict[str, list[str]]:
    """Parse source_rules.txt into {group name: [rule, ...]}."""
    groups: dict[str, list[str]] = {}
    current: str | None = None
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#") and not line.startswith("# group:"):
            continue
        header = re.match(r"^#\s*group:\s*(.+?)\s*$", line)
        if header:
            current = header.group(1)
            if current not in GROUP_BY_NAME:
                raise ValueError(f"{path}:{number}: unknown group: {current}")
            groups.setdefault(current, [])
            continue
        if current is None:
            raise ValueError(f"{path}:{number}: rule before any '# group:' header")
        groups[current].append(line)
    return groups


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


def render_clash(group: Group, rules: list[str]) -> str:
    lines = [
        f"# {group.title}",
        f"# {group.subtitle}",
        f"# 来源：整理自用户原始规则（{len(rules)} 条）",
        "",
        "payload:",
    ]
    for rule in rules:
        lines.append(f"  - '{rule}'")
    return "\n".join(lines) + "\n"


def render_surge(group: Group, rules: list[str]) -> str:
    lines = [
        f"# {group.title}",
        f"# {group.subtitle}",
        f"# 共 {len(rules)} 条",
    ]
    lines.extend(rules)
    return "\n".join(lines) + "\n"


def expected_outputs(root: Path, groups: dict[str, list[str]]) -> dict[Path, str]:
    outputs: dict[Path, str] = {}
    for group in GROUPS:
        rules = groups.get(group.name)
        if rules is None:
            raise ValueError(f"group missing from source: {group.name}")
        outputs[CLASH_DIR / f"{group.clash}.yaml"] = render_clash(group, rules)
        outputs[SURGE_DIR / f"{group.surge}.list"] = render_surge(group, rules)
    return outputs


def check_main_configs(root: Path) -> list[str]:
    """Verify both main configs reference every group with the expected policy."""
    failures: list[str] = []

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
    for name in clash_rules:
        if name not in {group.clash for group in GROUPS}:
            failures.append(f"{CLASH_MAIN}: RULE-SET references unknown provider: {name}")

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
    for name in surge_rules:
        if name not in {group.surge for group in GROUPS}:
            failures.append(f"{SURGE_MAIN}: RULE-SET references unknown set: {name}")

    return failures


def check_readme_counts(root: Path, groups: dict[str, list[str]]) -> list[str]:
    """Keep the rule-count column of the README table in sync with the source."""
    failures: list[str] = []
    readme = (root / README_FILE).read_text(encoding="utf-8")
    rows = re.findall(r"^\|\s*\d+\s*\|.*?\|\s*`?([a-z0-9-]+)\.yaml`?\s*\|.*?\|\s*(\d+)\s*\|", readme, re.MULTILINE)
    if not rows:
        failures.append(f"{README_FILE}: rule-count table not found")
        return failures
    for clash_name, count in rows:
        group = next((g for g in GROUPS if g.clash == clash_name), None)
        if group is None:
            failures.append(f"{README_FILE}: unknown rule set {clash_name}.yaml")
            continue
        actual = len(groups.get(group.name, []))
        if int(count) != actual:
            failures.append(f"{README_FILE}: {group.name} shows {count} rules, source has {actual}")
    return failures


def build_mrs(root: Path, outputs: dict[Path, str], mihomo: str) -> list[Path]:
    """Convert every Clash provider to .mrs with the mihomo binary."""
    written: list[Path] = []
    for relative in sorted(outputs):
        if relative.suffix != ".yaml" or relative.parent != CLASH_DIR:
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
    groups = parse_source(root / SOURCE_FILE)

    for group in GROUPS:
        for rule in groups.get(group.name, []):
            validate_rule(group.name, rule)
        seen: set[str] = set()
        for rule in groups.get(group.name, []):
            if rule in seen:
                raise ValueError(f"{group.name}: duplicate rule: {rule}")
            seen.add(rule)

    outputs = expected_outputs(root, groups)
    failures: list[str] = []

    if args.check:
        for relative, expected in outputs.items():
            destination = root / relative
            if not destination.exists():
                failures.append(f"missing generated file: {relative}")
            elif destination.read_text(encoding="utf-8") != expected:
                failures.append(f"stale generated file: {relative}")
        failures.extend(check_main_configs(root))
        failures.extend(check_readme_counts(root, groups))
        if failures:
            for failure in failures:
                print(f"ERROR: {failure}")
            return 1
        print(f"All {len(outputs)} generated rule files are up to date.")
        return 0

    for relative, content in outputs.items():
        destination = root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8", newline="\n")

    message = f"Generated {len(outputs)} rule files."
    if args.mrs:
        mihomo = shutil.which(args.mihomo)
        if not mihomo:
            print(f"ERROR: {args.mihomo} not found in PATH; cannot build .mrs files.", file=sys.stderr)
            return 1
        written = build_mrs(root, outputs, mihomo)
        message += f" Built {len(written)} .mrs files."

    print(message)
    for group in GROUPS:
        print(f"  {group.name:<14} {len(groups[group.name]):>4} rules  "
              f"clash/ruleset/{group.clash}.yaml  surge/ruleset/{group.surge}.list")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

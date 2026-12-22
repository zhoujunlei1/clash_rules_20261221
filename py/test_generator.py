"""Exercise the generator's success and failure paths on a throwaway copy.

Run with ``python py/test_generator.py`` from the repository root (or anywhere;
the paths below are resolved relative to this file). Every case copies the
repository into a temporary directory, mutates it, and asserts on the
generator's exit status and output, so the real tree is never touched.
"""

import json
import shutil
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = "py/generate_rules.py"
TMP = Path(tempfile.mkdtemp(prefix="clash-rules-test-"))



def run(args):
    return subprocess.run(
        [sys.executable, SCRIPT, *args],
        cwd=TMP,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _ignore(directory, names):
    return [name for name in names if name in {".git", "__pycache__"}]


def fresh_copy():
    if TMP.exists():
        shutil.rmtree(TMP, onerror=_force_remove)
    shutil.copytree(REPO, TMP, ignore=_ignore)


def _force_remove(func, path, _exc):
    """git object files are read-only; clear the flag and retry."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


def expect(label, result, needle, should_pass=False):
    if isinstance(result, str):
        out, code = result, 0
    else:
        out, code = result.stdout + result.stderr, result.returncode
    ok = needle in out
    if should_pass:
        ok = ok and code == 0
    else:
        ok = ok and code != 0
    print(f"{'PASS' if ok else 'FAIL'}  {label}  (exit={code})")
    if not ok:
        print("      " + out.strip().replace("\n", "\n      ")[:600])
    return ok


def expect_absent(label, path):
    ok = not path.exists()
    print(f"{'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        print(f"      unexpected file: {path}")
    return ok


results = []

# 1. baseline check
fresh_copy()
baseline = run(["--check"])
results.append(expect("baseline --check passes", baseline, "up to date", should_pass=True))
import re as _re
_match = _re.search(r"All (\d+) generated files", baseline.stdout)
BASELINE_FILES = int(_match.group(1)) if _match else 0

# 2. regenerate after touching the source
fresh_copy()
src = TMP / "source_rules.txt"
text = src.read_text(encoding="utf-8").replace("DOMAIN-SUFFIX,runwayml.com", "DOMAIN-SUFFIX,runwayml-newtest.example")
src.write_text(text, encoding="utf-8")
results.append(expect("stale file detected", run(["--check"]), "stale generated file"))
regen = run([])
results.append(
    expect(
        "regeneration keeps the same file count",
        regen,
        f"Generated {BASELINE_FILES} files",
        should_pass=True,
    )
)
ai_yaml = (TMP / "clash" / "ruleset" / "ai.yaml").read_text(encoding="utf-8")
results.append(expect("new value written", ai_yaml, "DOMAIN-SUFFIX,runwayml-newtest.example", should_pass=True))
results.append(expect("check clean after regen", run(["--check"]), "up to date", should_pass=True))

# 2b. the CN-AI group ships in both formats and is referenced by both main configs
cn_ai_yaml = (TMP / "clash" / "ruleset" / "cn-ai.yaml").read_text(encoding="utf-8")
results.append(expect("cn-ai clash file written", cn_ai_yaml, "DOMAIN-SUFFIX,deepseek.com", should_pass=True))
cn_ai_list = (TMP / "surge" / "ruleset" / "CN-AI.list").read_text(encoding="utf-8")
results.append(expect("cn-ai surge file written", cn_ai_list, "DOMAIN-SUFFIX,deepseek.com", should_pass=True))
results.append(
    expect(
        "cn-ai referenced by clash main config",
        (TMP / "clash" / "main-config.yaml").read_text(encoding="utf-8"),
        "RULE-SET,cn-ai,DIRECT",
        should_pass=True,
    )
)
results.append(
    expect(
        "cn-ai referenced by surge main config",
        (TMP / "surge" / "main-config.conf").read_text(encoding="utf-8"),
        "ruleset/CN-AI.list, DIRECT",
        should_pass=True,
    )
)

# 2c. the new app groups ship in both formats and are referenced by both main configs
for group, clash_file, surge_file, policy in (
    ("Gaming", "gaming", "Gaming", "Gaming"),
    ("Social", "social", "Social", "Social"),
    ("Microsoft", "microsoft", "Microsoft", "DIRECT"),
):
    results.append(
        expect(
            f"{group} clash file written",
            (TMP / "clash" / "ruleset" / f"{clash_file}.yaml").read_text(encoding="utf-8"),
            "payload:",
            should_pass=True,
        )
    )
    results.append(
        expect(
            f"{group} surge file written",
            (TMP / "surge" / "ruleset" / f"{surge_file}.list").read_text(encoding="utf-8"),
            "DOMAIN",
            should_pass=True,
        )
    )
    results.append(
        expect(
            f"{group} referenced by clash main config",
            (TMP / "clash" / "main-config.yaml").read_text(encoding="utf-8"),
            f"RULE-SET,{clash_file},{policy}",
            should_pass=True,
        )
    )
    results.append(
        expect(
            f"{group} referenced by surge main config",
            (TMP / "surge" / "main-config.conf").read_text(encoding="utf-8"),
            f"ruleset/{surge_file}.list, {policy}",
            should_pass=True,
        )
    )

# 2d. domain and IP rules live in separate files
IP_GROUPS = (
    ("LAN", "lan", "LAN", "DIRECT"),
    ("Streaming", "streaming", "Streaming", "Streaming"),
    ("Google", "google", "Google", "Google-Dev"),
    ("X-Telegram", "x-telegram", "X-Telegram", "X-Telegram"),
    ("Social", "social", "Social", "Social"),
    ("Apple", "apple", "Apple", "Apple"),
    ("CN-Tencent", "cn-tencent", "CN-Tencent", "DIRECT"),
    ("CN-Other", "cn-other", "CN-Other", "DIRECT"),
)

clash_main = (TMP / "clash" / "main-config.yaml").read_text(encoding="utf-8")
surge_main = (TMP / "surge" / "main-config.conf").read_text(encoding="utf-8")

for name, clash, surge, policy in IP_GROUPS:
    clash_ip = TMP / "clash" / "ruleset" / f"{clash}-ip.yaml"
    surge_ip = TMP / "surge" / "ruleset" / f"{surge}-IP.list"
    results.append(expect(f"{name} clash IP file written", clash_ip.read_text(encoding="utf-8"), "payload:", should_pass=True))
    results.append(expect(f"{name} surge IP file written", surge_ip.read_text(encoding="utf-8"), "IP-CIDR", should_pass=True))

    ip_payload = [
        line.strip()[2:].strip().strip("'")
        for line in clash_ip.read_text(encoding="utf-8").splitlines()
        if line.strip().startswith("- '")
    ]
    results.append(
        expect(
            f"{name} clash IP file holds only IP rules",
            "OK: every payload line is an IP rule"
            if all(item.startswith(("IP-CIDR", "IP-CIDR6", "SRC-IP-CIDR")) for item in ip_payload)
            else "DOMAIN rule leaked into an IP file",
            "OK:",
            should_pass=True,
        )
    )

    domain_yaml = (TMP / "clash" / "ruleset" / f"{clash}.yaml").read_text(encoding="utf-8")
    results.append(
        expect(
            f"{name} clash domain file holds no IP rules",
            "OK: no IP rule in the domain file"
            if "IP-CIDR" not in domain_yaml and "SRC-IP-CIDR" not in domain_yaml
            else "IP rule leaked into a domain file",
            "OK:",
            should_pass=True,
        )
    )

    results.append(
        expect(
            f"{name} IP rule-set referenced by clash main config",
            clash_main,
            f"RULE-SET,{clash}-ip,{policy}",
            should_pass=True,
        )
    )
    results.append(
        expect(
            f"{name} IP rule-set referenced by surge main config",
            surge_main,
            f"ruleset/{surge}-IP.list, {policy}",
            should_pass=True,
        )
    )
    results.append(
        expect(
            f"{name} domain rule-set precedes the IP rule-set (clash)",
            str(clash_main.index(f"RULE-SET,{clash},") < clash_main.index(f"RULE-SET,{clash}-ip,")),
            "True",
            should_pass=True,
        )
    )
    results.append(
        expect(
            f"{name} domain rule-set precedes the IP rule-set (surge)",
            str(surge_main.index(f"ruleset/{surge}.list,") < surge_main.index(f"ruleset/{surge}-IP.list,")),
            "True",
            should_pass=True,
        )
    )

for name, clash, surge, _policy in (("AI", "ai", "AI", "AI"), ("AdBlock", "adblock", "AdBlock", "AdBlock")):
    results.append(expect_absent(f"{name} has no clash IP file", TMP / "clash" / "ruleset" / f"{clash}-ip.yaml"))
    results.append(expect_absent(f"{name} has no surge IP file", TMP / "surge" / "ruleset" / f"{surge}-IP.list"))

# 2e. an IP rule-set referenced by a group without IP rules is rejected
fresh_copy()
conf = TMP / "clash" / "main-config.yaml"
conf.write_text(
    conf.read_text(encoding="utf-8").replace(
        "  - RULE-SET,adblock,AdBlock",
        "  - RULE-SET,adblock,AdBlock\n  - RULE-SET,adblock-ip,AdBlock",
    ),
    encoding="utf-8",
)
results.append(expect("bogus IP reference rejected", run(["--check"]), "has no IP rules"))

fresh_copy()
conf = TMP / "clash" / "main-config.yaml"
conf.write_text(
    conf.read_text(encoding="utf-8").replace(
        "  - RULE-SET,google-ip,Google-Dev\n", ""
    ),
    encoding="utf-8",
)
results.append(expect("missing IP reference detected", run(["--check"]), "RULE-SET,google-ip expects Google-Dev"))

fresh_copy()
conf = TMP / "clash" / "main-config.yaml"
text = conf.read_text(encoding="utf-8")
conf.write_text(
    text.replace("  - RULE-SET,google-ip,Google-Dev\n", "")
    .replace(
        "  - RULE-SET,google,Google-Dev",
        "  - RULE-SET,google-ip,Google-Dev\n  - RULE-SET,google,Google-Dev",
    ),
    encoding="utf-8",
)
results.append(expect("IP before domain rejected", run(["--check"]), "must come before"))

# 2f. application level: one file per application, in both formats
fresh_copy()
openai_clash = (TMP / "clash" / "ruleset" / "apps" / "openai.yaml").read_text(encoding="utf-8")
openai_surge = (TMP / "surge" / "ruleset" / "apps" / "openai.list").read_text(encoding="utf-8")
results.append(expect("openai app file written (clash)", openai_clash, "DOMAIN-SUFFIX,openai.com", should_pass=True))
results.append(expect("openai app file written (surge)", openai_surge, "DOMAIN-SUFFIX,openai.com", should_pass=True))
results.append(expect("clash provider template written", (TMP / "clash" / "app-providers.yaml").read_text(encoding="utf-8"), "app-openai:", should_pass=True))
results.append(expect("surge ruleset template written", (TMP / "surge" / "app-rulesets.conf").read_text(encoding="utf-8"), "ruleset/apps/openai.list", should_pass=True))

telegram_app_ip = (TMP / "clash" / "ruleset" / "apps" / "telegram-ip.yaml").read_text(encoding="utf-8")
results.append(expect("telegram app IP file written", telegram_app_ip, "IP-CIDR", should_pass=True))
results.append(
    expect(
        "telegram app domain file holds no IP rule",
        "OK: no IP rule in the application domain file"
        if "IP-CIDR" not in (TMP / "clash" / "ruleset" / "apps" / "telegram.yaml").read_text(encoding="utf-8")
        else "IP rule leaked into an application domain file",
        "OK:",
        should_pass=True,
    )
)

# the application rules must add up to the group rules
fresh_copy()
src = TMP / "source_rules.txt"
src.write_text(
    src.read_text(encoding="utf-8").replace(
        "# group: AI\n", "# group: AI\nDOMAIN-SUFFIX,orphan-rule.example\n", 1
    ),
    encoding="utf-8",
)
results.append(expect("group/application mismatch detected", run(["--check"]), "application rules do not match"))

# an application must not lose its own rules
fresh_copy()
src = TMP / "source_rules.txt"
src.write_text(src.read_text(encoding="utf-8").replace("# app: openai", "# app: openai-typo"), encoding="utf-8")
results.append(expect("unknown app rejected", run([]), "unknown app"))

# an application filed under the wrong group is rejected
fresh_copy()
src = TMP / "source_rules.txt"
src.write_text(src.read_text(encoding="utf-8").replace("# group: AI\n", "# group: Dev\n", 1), encoding="utf-8")
results.append(expect("app in the wrong group rejected", run([]), "belongs to group"))

# a stale application file is detected
fresh_copy()
app_file = TMP / "clash" / "ruleset" / "apps" / "openai.yaml"
app_file.write_text(app_file.read_text(encoding="utf-8") + "  - 'DOMAIN-SUFFIX,stale.example'\n", encoding="utf-8")
results.append(expect("stale application file detected", run(["--check"]), "stale generated file"))

# an orphaned application file is detected
fresh_copy()
(TMP / "clash" / "ruleset" / "apps" / "ghost.yaml").write_text("payload:\n  - 'DOMAIN-SUFFIX,ghost.example'\n", encoding="utf-8")
results.append(expect("orphaned application file detected", run(["--check"]), "orphaned generated file"))

# 3. policy drift in the main configs
fresh_copy()
conf = TMP / "clash" / "main-config.yaml"
conf.write_text(conf.read_text(encoding="utf-8").replace("- RULE-SET,ai,AI", "- RULE-SET,ai,DIRECT"), encoding="utf-8")
results.append(expect("clash policy drift detected", run(["--check"]), "RULE-SET,ai expects AI"))

fresh_copy()
sconf = TMP / "surge" / "main-config.conf"
sconf.write_text(sconf.read_text(encoding="utf-8").replace("ruleset/AI.list, AI", "ruleset/AI.list, DIRECT"), encoding="utf-8")
results.append(expect("surge policy drift detected", run(["--check"]), "ruleset/AI.list expects AI"))

# 3b. a policy used by the rules but missing from the proxy groups
fresh_copy()
conf = TMP / "clash" / "main-config.yaml"
conf.write_text(
    conf.read_text(encoding="utf-8").replace(
        "#   - name: Dev\n#     type: select\n#     proxies: [PROXY, 自动选择]\n", ""
    ),
    encoding="utf-8",
)
results.append(expect("clash policy without proxy-group detected", run(["--check"]), "policy Dev has no proxy-group"))

fresh_copy()
sconf = TMP / "surge" / "main-config.conf"
sconf.write_text(
    sconf.read_text(encoding="utf-8").replace("Gaming    = select, PROXY, 节点A, 节点B\n", ""),
    encoding="utf-8",
)
results.append(expect("surge policy without proxy group detected", run(["--check"]), "policy Gaming has no proxy group"))

# 4. README count drift
fresh_copy()
readme = TMP / "README.md"
readme.write_text(readme.read_text(encoding="utf-8").replace("| 11 | DIRECT |", "| 12 | DIRECT |"), encoding="utf-8")
results.append(expect("README count drift detected", run(["--check"]), "file table does not match"))

# 4b. every upstream source must target a known group
fresh_copy()
manifest = json.loads((TMP / "py" / "upstream_sources.json").read_text(encoding="utf-8"))
known_apps = set(manifest["apps"])
unknown = [s["id"] for s in manifest["sources"] if s["app"] not in known_apps]
results.append(expect("upstream manifest targets known apps", "\n".join(unknown) or "ok", "ok", should_pass=True))
unknown_group = [key for key, app in manifest["apps"].items() if app["group"] not in {
    "LAN", "AdBlock", "CN-Finance", "Finance", "Crypto", "AI", "CN-AI", "CN-Direct", "Dev",
    "Streaming", "Google", "Gaming", "X-Telegram", "Social", "Apple", "Microsoft",
    "CN-ByteDance", "CN-Tencent", "CN-Alibaba", "CN-Other",
}]
results.append(expect("app registry targets known groups", "\n".join(unknown_group) or "ok", "ok", should_pass=True))

# 4c. the source file keeps its managed blocks
fresh_copy()
source_text = (TMP / "source_rules.txt").read_text(encoding="utf-8")
results.append(
    expect(
        "source_rules.txt keeps upstream blocks",
        source_text,
        "# >>> upstream >>>",
        should_pass=True,
    )
)

# 5. malformed input
fresh_copy()
src = TMP / "source_rules.txt"
src.write_text(src.read_text(encoding="utf-8").replace("DOMAIN-SUFFIX,local", "DOMAIN-SUFFIX,local,DIRECT"), encoding="utf-8")
results.append(expect("policy in source rejected", run([]), "expected 'TYPE,VALUE'"))

fresh_copy()
src = TMP / "source_rules.txt"
src.write_text(src.read_text(encoding="utf-8").replace("IP-CIDR,10.0.0.0/8", "IP-CIDR,10.0.0.0/99"), encoding="utf-8")
results.append(expect("invalid CIDR rejected", run([]), "invalid CIDR"))

fresh_copy()
src = TMP / "source_rules.txt"
src.write_text(
    src.read_text(encoding="utf-8").replace(
        "DOMAIN-SUFFIX,local\nDOMAIN-SUFFIX,lan",
        "DOMAIN-SUFFIX,local\nDOMAIN-SUFFIX,local\nDOMAIN-SUFFIX,lan",
    ),
    encoding="utf-8",
)
results.append(expect("duplicate rule rejected", run([]), "duplicate rule"))

fresh_copy()
src = TMP / "source_rules.txt"
src.write_text(src.read_text(encoding="utf-8").replace("DOMAIN-SUFFIX,local", "WHATVER,local"), encoding="utf-8")
results.append(expect("unknown rule type rejected", run([]), "unsupported rule type"))

fresh_copy()
src = TMP / "source_rules.txt"
src.write_text(src.read_text(encoding="utf-8").replace("# group: LAN", "# group: Nope"), encoding="utf-8")
results.append(expect("unknown group rejected", run([]), "unknown group"))

# 6. --mrs without mihomo
fresh_copy()
results.append(expect("mrs without mihomo fails cleanly", run(["--mrs"]), "not found in PATH"))

print(f"\n{sum(results)}/{len(results)} passed")
shutil.rmtree(TMP, onerror=_force_remove)
sys.exit(0 if all(results) else 1)

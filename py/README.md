# py

规则集生成与上游同步工具。`source_rules.txt` 是唯一真源，本目录下的脚本负责把它渲染成
20 个 Clash 域名规则集（`clash/ruleset/*.yaml`）和 20 个 Surge 域名规则集（`surge/ruleset/*.list`），
外加 8 个含 IP/CIDR 规则的分组各自再生成一份 IP 规则集（`*-ip.yaml` / `*-IP.list`）。

源文件还有第二层：`# app:` 头标出每个应用，脚本会再渲染一层应用级规则文件
（`clash/ruleset/apps/*.yaml`、`surge/ruleset/apps/*.list`），并生成两个引用模板
`clash/app-providers.yaml`、`surge/app-rulesets.conf`。

| 文件 | 作用 |
|------|------|
| `generate_rules.py` | 把 `source_rules.txt` 渲染成 Clash / Surge 规则文件，并更新 README 对照表 |
| `sync_upstream.py` | 从上游仓库抓取规则，写入 `source_rules.txt` 的托管区块 |
| `upstream_sources.json` | 上游清单：数据源地址、格式、目标应用、黑名单；顶层的 `apps` 是应用注册表（应用 → 所属分组 / 名称 / 说明） |
| `test_generator.py` | 端到端回归测试：把仓库复制到临时目录，逐个制造「应通过 / 应报错」的场景并断言退出码与输出（CI 每次推送都会跑） |

## 用法

```bash
# 重新生成全部规则文件（当前 380 个）
python py/generate_rules.py

# 只校验不写文件（CI 用；不一致时退出码为 1）
python py/generate_rules.py --check

# 额外生成 .mrs 二进制规则集（需要 PATH 里有 mihomo）
python py/generate_rules.py --mrs

# 跑回归测试（纯标准库，不联网，不修改真实仓库）
python py/test_generator.py
```

## 上游同步

`source_rules.txt` 里每个组都有一段托管区块，内容来自公开上游项目：

```
# >>> upstream >>>
# 自动同步区块 —— 由 py/sync_upstream.py 生成，请勿手工编辑
DOMAIN-SUFFIX,openai.com
...
# <<< upstream <<<
```

```bash
# 抓取上游并刷新托管区块
python py/sync_upstream.py

# 只看每个来源抓到多少条
python py/sync_upstream.py --summary

# 只检查是否落后于上游，不写文件（CI 用）
python py/sync_upstream.py --check

# 首次迁移用：把已经被上游覆盖的手工规则交给上游接管
python py/sync_upstream.py --adopt
```

规则：

- **手工规则优先**：托管区块里不会出现与手工规则同名的域名。
- **全局去重**：同名域名只保留优先级最高的那个组（顺序见 `generate_rules.py` 的 `GROUPS`）。
- **黑名单**：`upstream_sources.json` 里每个源的 `exclude` 是正则黑名单，用来剔除遥测、广告、
  过宽的公共认证域和测试域名。
- **新增数据源**：往 `upstream_sources.json` 的 `sources` 里加一条即可。`format` 支持
  `v2fly`（`domain-list-community` 的 `data/` 文件，自动展开 `include:`）、
  `clash`（Clash 规则集的 `payload` 列表）、`surge` / `list`（一行一条 `类型,值`）。

`.github/workflows/sync-upstream.yml` 每天 UTC 03:00 自动跑一遍同步并提交，
`.github/workflows/check-upstream.yml` 在 PR 上报告是否落后于上游。

## 分组映射表

脚本里的 `GROUPS` 是一张对照表，描述每个分组该生成哪些文件、以及该分组在主配置里
对应哪个策略：

| 字段 | 含义 |
|------|------|
| `name` | `source_rules.txt` 里的 `# group:` 名称 |
| `clash` | `clash/ruleset/<clash>.yaml` |
| `surge` | `surge/ruleset/<surge>.list` |
| `clash_ip` / `surge_ip` | 该组 IP 文件名（由 `clash` / `surge` 自动派生：`google` → `google-ip`、`Google` → `Google-IP`） |
| `policy` | 该分组在主配置 `RULE-SET` 行上使用的策略名 |
| `title` / `subtitle` | 生成文件的头两行注释 |

规则行里不含策略，策略只在这里声明一次，由主配置的 `RULE-SET,名称,策略` 引用。

域名规则与 IP/CIDR 规则**分文件存放**：每组固定生成 `clash` / `surge` 两个域名文件，
只有当该组确实含 IP/CIDR 规则时才额外生成 `clash_ip` / `surge_ip` 两个 IP 文件
（避免留下 11 个空文件）。主配置里域名规则集必须排在 IP 规则集前面，`--check` 会强制这一点。

应用级文件同理：每个应用生成 `clash/ruleset/apps/<key>.yaml` 与 `surge/ruleset/apps/<key>.list`，
含 IP 的应用再生成 `<key>-ip.yaml` / `<key>-IP.list`。应用 key 来自 `upstream_sources.json` 的
`apps` 注册表，文件名只允许小写字母、数字和连字符。

## `--check` 校验的内容

1. 全部生成文件（分组级 + 应用级 + 两个模板）与 `source_rules.txt` 渲染结果是否逐字节一致
2. 每个分组的规则是否恰好等于该组所有应用规则之和（组里多出一条没归应用的规则会报错）
3. 应用是否只属于一个分组，且与 `upstream_sources.json` 的注册表一致
4. `clash/main-config.yaml` 与 `surge/main-config.conf` 里每个分组的 `RULE-SET` 策略
   是否与 `GROUPS` 表一致，有无多余或缺失的引用
5. 含 IP 规则的分组是否引用了对应的 IP 规则集、不含 IP 规则的分组是否多余引用
6. 每组的域名规则集是否排在 IP 规则集之前（域名命中即短路，避免多余的 DNS 解析）
7. 两个主配置里引用的每个策略名（含 `MATCH` / `FINAL` 兜底）是否都有对应的 proxy-group / proxy group
8. 是否存在被更高优先级组的父域遮蔽的「死规则」（如 `xxx.akadns.net` 被 `DOMAIN-SUFFIX,akadns.net` 吞掉）；
   确属有意为之的写在 `SHADOW_ALLOWED` 白名单里，白名单条目失效也会报错
9. 根目录 README 的分组对照表与应用对照表是否与源文件一致

另外，脚本在生成前会拒绝这些输入：规则行不是 `TYPE,VALUE`、未知规则类型、
非法 CIDR、同一分组内重复规则、出现未登记的分组名。

## 关于 `.mrs`

`.mrs` 是 Mihomo 的二进制规则集格式，需要 `mihomo` 可执行文件：

```bash
mihomo convert-ruleset classical yaml clash/ruleset/ai.yaml clash/ruleset/ai.mrs
```

脚本用 `--mrs` 批量调用这条命令；PATH 里找不到 `mihomo` 时会直接报错退出，
不会写出半成品文件。

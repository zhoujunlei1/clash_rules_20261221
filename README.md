# 分文件规则集说明

共 **16 个策略组 / 616 条规则**，Clash 与 Surge 两套格式，内容一一对应（同一分组、同一顺序）。
原始单文件整理版保留在 `source_rules.txt`（按 `# group:` 分段，便于以后增删后重新生成）。

## 规则行格式

规则行只保留 **类型 + 域名/IP** 两个字段，策略名不再写进规则里：

```
DOMAIN-SUFFIX,openai.com
IP-CIDR,192.168.0.0/16
```

策略统一由主配置里的 `RULE-SET` 行指定（`RULE-SET,ai,AI`）。这正是 Clash/Mihomo `behavior: classical` 与 Surge `RULE-SET` 的标准格式：规则集内不写策略，命中后走引用处指定的策略。

## 目录结构

```
clash_rules_20261221/
├── source_rules.txt              # 整理后的原始规则（分组注释版，唯一真源）
├── clash/
│   ├── main-config.yaml          # 主配置示例：rule-providers + rules + 策略组注释
│   └── ruleset/                  # 16 个 classical 规则文件（类型+域名/IP，不含策略）
├── surge/
    ├── main-config.conf          # Surge [Rule] / [Proxy Group] 片段
    └── ruleset/                  # 16 个 .list 规则文件（类型+域名/IP，不含策略）
└── py/
    ├── generate_rules.py         # 生成脚本：source_rules.txt → 32 个规则文件
    └── README.md                 # 脚本用法与校验项说明
```

## 文件对照表

| # | 分组 | Clash 文件 | Surge 文件 | 条数 | 策略 |
|---|------|-----------|-----------|-----:|------|
| 1 | 内网 | `lan.yaml` | `LAN.list` | 11 | DIRECT |
| 2 | 广告拦截 | `adblock.yaml` | `AdBlock.list` | 80 | AdBlock |
| 3 | 国内金融 | `cn-finance.yaml` | `CN-Finance.list` | 61 | DIRECT |
| 4 | 境外金融 | `finance.yaml` | `Finance.list` | 29 | Finance-Bank |
| 5 | 加密/U 卡 | `crypto.yaml` | `Crypto.list` | 44 | Crypto-UCard |
| 6 | AI | `ai.yaml` | `AI.list` | 49 | AI |
| 7 | 开发 | `dev.yaml` | `Dev.list` | 25 | Dev |
| 8 | Google | `google.yaml` | `Google.list` | 9 | Google-Dev |
| 9 | 流媒体 | `streaming.yaml` | `Streaming.list` | 20 | Streaming |
| 10 | X/Telegram | `x-telegram.yaml` | `X-Telegram.list` | 22 | X-Telegram |
| 11 | Meta | `meta.yaml` | `Meta.list` | 13 | Meta |
| 12 | Apple | `apple.yaml` | `Apple.list` | 25 | Apple |
| 13 | 字节系 | `cn-bytedance.yaml` | `CN-ByteDance.list` | 47 | DIRECT |
| 14 | 腾讯系 | `cn-tencent.yaml` | `CN-Tencent.list` | 22 | DIRECT |
| 15 | 阿里系 | `cn-alibaba.yaml` | `CN-Alibaba.list` | 37 | DIRECT |
| 16 | 其他国内 | `cn-other.yaml` | `CN-Other.list` | 122 | DIRECT |

合计 616 条。

表中「策略」是该分组的统一策略，写在主配置的 `RULE-SET` 行上；规则文件本身只含类型与域名/IP。

## 优先级（从高到低）

内网 → 广告 → 国内金融 → 境外金融 → 加密 → AI → 开发 → Google → 流媒体 → X/Telegram → Meta → Apple → 国内字节/腾讯/阿里/其他 → `GEOSITE private` / `GEOSITE cn` / `GEOIP CN` → `MATCH,PROXY`

## 用法

### Clash Verge / Mihomo
1. 把 `clash/ruleset/` 整个目录放到 profiles 目录下（与 `main-config.yaml` 同级）。
2. 在 `main-config.yaml` 里补上自己的 `proxies`，并按注释启用 `proxy-groups`。
3. `rule-providers` 用 `behavior: classical`，规则行写成 `DOMAIN-SUFFIX,域名` 即可，**不要在规则行里追加策略名**；策略写在 `rules:` 的 `RULE-SET,名称,策略` 上。
4. 策略名必须与主配置里引用的名字一致：`AdBlock`、`Finance-Bank`、`Crypto-UCard`、`AI`、`Dev`、`Google-Dev`、`Streaming`、`X-Telegram`、`Meta`、`Apple`、`PROXY`。

### Surge
1. `surge/ruleset/` 与 `surge/main-config.conf` 放同一目录。
2. 把 `main-config.conf` 中 `[Rule]`、`[Proxy Group]` 段落合并进自己的配置文件。
3. 规则文件一行一条规则、不带策略，策略在 `[Rule]` 的 `RULE-SET, 路径, 策略` 上指定。
4. 规则文件也可以改写成远程 URL：`RULE-SET, https://your-host/AI.list, AI`。

### 修改规则的正确方式
改 `source_rules.txt`（按 `# group:` 分段，规则行同样只写 `类型,域名/IP`），然后重新生成 32 个规则文件：

```bash
python py/generate_rules.py          # 重新生成
python py/generate_rules.py --check  # 只校验，不写文件
```

不要直接手改 `clash/ruleset/` 和 `surge/ruleset/` 里的文件，生成脚本会覆盖它们。

生成脚本会做这些事：

- 按 `# group:` 分段把 `source_rules.txt` 渲染成 16 个 Clash YAML + 16 个 Surge LIST
- 生成前校验规则格式（必须是 `类型,域名/IP`、类型合法、CIDR 合法、同组内不重复）
- `--check` 时比对已生成文件是否与源文件同步，并核对两个主配置里的 `RULE-SET` 策略与本 README 对照表的条数

分组与策略的对应关系写在脚本的 `GROUPS` 表里（分组 → Clash 文件名 / Surge 文件名 / 策略名 / 头部注释），落到主配置的 `RULE-SET` 行上。仓库还带了一条 GitHub Actions 工作流（`.github/workflows/check-rules.yml`），每次推送都会跑 `--check`，防止规则文件与源文件脱节。

## 与原始规则相比的修正

- 删除 `DOMAIN-SUFFIX,cn,DIRECT`（会误伤所有 `.cn`，且与 `GEOSITE,cn` 冗余）
- `googlesyndication.com` 整域拦截，替代 `pagead2` / `tpc` 两条
- `GitHub/npm/PyPI/Docker/Cloudflare/Vercel/Discord` 从 `Google-Dev` 拆出为 `Dev`
- `YouTube` 组改名 `Streaming`（实际含 Netflix/Twitch/TikTok/Spotify）
- 删除 `transferwise.com`（`wise.com` 已覆盖）
- `githubusercontent.com` 与 `github.com` 统一到 `Dev`
- 腾讯系的斗鱼、虎牙、酷狗、酷我移入 `CN-Tencent`；阿里系的飞书、夸克、UC、网盘、飞猪移入 `CN-Alibaba`
- 全部规则行去掉了策略名，只保留 `类型,域名/IP`；`IP-CIDR` 行原本带的 `no-resolve`（54 条）也一并去掉，如需该行为请自行在网段后补 `,no-resolve`

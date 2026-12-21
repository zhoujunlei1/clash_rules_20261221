# 分文件规则集说明

共 **16 个策略组 / 616 条规则**，Clash 与 Surge 两套格式，内容一一对应（同一分组、同一顺序）。
原始单文件整理版保留在 `source_rules.txt`（按 `# group:` 分段，便于以后增删后重新生成）。

## 目录结构

```
clash_rules_20261221/
├── source_rules.txt              # 整理后的原始规则（分组注释版，唯一真源）
├── clash/
│   ├── main-config.yaml          # 主配置示例：rule-providers + rules + 策略组注释
│   └── ruleset/                  # 16 个 classical 格式规则文件
└── surge/
    ├── main-config.conf          # Surge [Rule] / [Proxy Group] 片段
    └── ruleset/                  # 16 个 .list 规则文件（Surge / Quantumult X 兼容）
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

## 优先级（从高到低）

内网 → 广告 → 国内金融 → 境外金融 → 加密 → AI → 开发 → Google → 流媒体 → X/Telegram → Meta → Apple → 国内字节/腾讯/阿里/其他 → `GEOSITE private` / `GEOSITE cn` / `GEOIP CN` → `MATCH,PROXY`

## 用法

### Clash Verge / Mihomo
1. 把 `clash/ruleset/` 整个目录放到 profiles 目录下（与 `main-config.yaml` 同级）。
2. 在 `main-config.yaml` 里补上自己的 `proxies`，并按注释启用 `proxy-groups`。
3. 策略名必须与规则中引用的名字一致：`AdBlock`、`Finance-Bank`、`Crypto-UCard`、`AI`、`Dev`、`Google-Dev`、`Streaming`、`X-Telegram`、`Meta`、`Apple`、`PROXY`。

### Surge
1. `surge/ruleset/` 与 `surge/main-config.conf` 放同一目录。
2. 把 `main-config.conf` 中 `[Rule]`、`[Proxy Group]` 段落合并进自己的配置文件。
3. 规则文件也可以改写成远程 URL：`RULE-SET, https://your-host/AI.list, AI`。

### 修改规则的正确方式
改 `source_rules.txt`（按 `# group:` 分段），然后重新跑生成脚本即可；不要直接手改 16 个文件，容易两边不一致。

## 与原始规则相比的修正

- 删除 `DOMAIN-SUFFIX,cn,DIRECT`（会误伤所有 `.cn`，且与 `GEOSITE,cn` 冗余）
- `googlesyndication.com` 整域拦截，替代 `pagead2` / `tpc` 两条
- `GitHub/npm/PyPI/Docker/Cloudflare/Vercel/Discord` 从 `Google-Dev` 拆出为 `Dev`
- `YouTube` 组改名 `Streaming`（实际含 Netflix/Twitch/TikTok/Spotify）
- 删除 `transferwise.com`（`wise.com` 已覆盖）
- `githubusercontent.com` 与 `github.com` 统一到 `Dev`
- 腾讯系的斗鱼、虎牙、酷狗、酷我移入 `CN-Tencent`；阿里系的飞书、夸克、UC、网盘、飞猪移入 `CN-Alibaba`

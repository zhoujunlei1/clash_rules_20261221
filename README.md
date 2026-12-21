# 分文件规则集说明

共 **19 个策略组 / 6384 条规则**，Clash 与 Surge 两套格式，内容一一对应（同一分组、同一顺序）。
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
│   └── ruleset/                  # 19 个域名规则文件 + 8 个 IP 规则文件（不含策略）
├── surge/
    ├── main-config.conf          # Surge [Rule] / [Proxy Group] 片段
    └── ruleset/                  # 19 个域名规则文件 + 8 个 IP 规则文件（不含策略）
└── py/
    ├── generate_rules.py         # 生成脚本：source_rules.txt → 54 个规则文件
    └── README.md                 # 脚本用法与校验项说明
```

## 域名与 IP 分开存放

每个策略组的**域名规则**和 **IP/CIDR 规则**拆成两个独立文件，互不混放：

| | Clash | Surge |
|---|-------|-------|
| 域名规则 | `clash/ruleset/google.yaml` | `surge/ruleset/Google.list` |
| IP 规则 | `clash/ruleset/google-ip.yaml` | `surge/ruleset/Google-IP.list` |

- 只有含 IP/CIDR 规则的分组才生成 IP 文件（当前 8 个组：LAN、Streaming、Google、X-Telegram、Social、Apple、CN-Tencent、CN-Other）；其余 11 个组没有 IP 规则，不生成空文件。
- 主配置里**域名规则集排在 IP 规则集前面**：域名命中即短路，不会走到 IP 规则，也就不会为了比对网段而额外触发一次 DNS 解析。
- 纯 IP 规则集可以单独引用 —— 只想用 Telegram 的官方网段时，直接引 `X-Telegram-IP.list` 即可。
- 文件命名：Clash 用小写连字符（`google-ip.yaml`），Surge 用 CamelCase（`Google-IP.list`）。

## 文件对照表

| # | 分组 | Clash 域名 | Clash IP | Surge 域名 | Surge IP | 域名 | IP | 合计 | 策略 |
|---|------|-----------|----------|-----------|----------|-----:|---:|-----:|------|
| 1 | 内网 | `lan.yaml` | `lan-ip.yaml` | `LAN.list` | `LAN-IP.list` | 3 | 8 | 11 | DIRECT |
| 2 | 广告拦截 | `adblock.yaml` | — | `AdBlock.list` | — | 80 | 0 | 80 | AdBlock |
| 3 | 国内金融 | `cn-finance.yaml` | — | `CN-Finance.list` | — | 61 | 0 | 61 | DIRECT |
| 4 | 境外金融 | `finance.yaml` | — | `Finance.list` | — | 29 | 0 | 29 | Finance-Bank |
| 5 | 加密/U 卡 | `crypto.yaml` | — | `Crypto.list` | — | 44 | 0 | 44 | Crypto-UCard |
| 6 | AI | `ai.yaml` | — | `AI.list` | — | 263 | 0 | 263 | AI |
| 7 | 国内 AI | `cn-ai.yaml` | — | `CN-AI.list` | — | 120 | 0 | 120 | DIRECT |
| 8 | 开发 | `dev.yaml` | — | `Dev.list` | — | 99 | 0 | 99 | Dev |
| 9 | 流媒体 | `streaming.yaml` | `streaming-ip.yaml` | `Streaming.list` | `Streaming-IP.list` | 488 | 18 | 506 | Streaming |
| 10 | Google | `google.yaml` | `google-ip.yaml` | `Google.list` | `Google-IP.list` | 842 | 28 | 870 | Google-Dev |
| 11 | 游戏平台 | `gaming.yaml` | — | `Gaming.list` | — | 445 | 0 | 445 | Gaming |
| 12 | X/Telegram | `x-telegram.yaml` | `x-telegram-ip.yaml` | `X-Telegram.list` | `X-Telegram-IP.list` | 49 | 15 | 64 | X-Telegram |
| 13 | 社交平台 | `social.yaml` | `social-ip.yaml` | `Social.list` | `Social-IP.list` | 516 | 14 | 530 | Social |
| 14 | Apple | `apple.yaml` | `apple-ip.yaml` | `Apple.list` | `Apple-IP.list` | 1698 | 10 | 1708 | Apple |
| 15 | Microsoft | `microsoft.yaml` | — | `Microsoft.list` | — | 676 | 0 | 676 | DIRECT |
| 16 | 字节系 | `cn-bytedance.yaml` | — | `CN-ByteDance.list` | — | 47 | 0 | 47 | DIRECT |
| 17 | 腾讯系 | `cn-tencent.yaml` | `cn-tencent-ip.yaml` | `CN-Tencent.list` | `CN-Tencent-IP.list` | 639 | 9 | 648 | DIRECT |
| 18 | 阿里系 | `cn-alibaba.yaml` | — | `CN-Alibaba.list` | — | 37 | 0 | 37 | DIRECT |
| 19 | 其他国内 | `cn-other.yaml` | `cn-other-ip.yaml` | `CN-Other.list` | `CN-Other-IP.list` | 123 | 23 | 146 | DIRECT |

合计 6384 条。

表中「策略」是该分组的统一策略，写在主配置的 `RULE-SET` 行上；规则文件本身只含类型与域名/IP。

## 优先级（从高到低）

内网 → 广告 → 国内金融 → 境外金融 → 加密 → AI → 国内 AI → 开发 → 流媒体 → Google → 游戏 → X/Telegram → 社交 → Apple → 微软 → 国内字节/腾讯/阿里/其他 → `GEOSITE private` / `GEOSITE cn` / `GEOIP CN` → `MATCH,PROXY`

同名域名只会出现在一个组里：同步脚本按这个优先级做全局去重，先命中的组拿到该域名。所以 `xbox.com` 归 `Gaming` 而不是 `Microsoft`，`github.com` 归 `Dev` 而不是 `Microsoft`，`youtube.com` 归 `Streaming` 而不是 `Google`。

## 用法

### Clash Verge / Mihomo
1. 把 `clash/ruleset/` 整个目录放到 profiles 目录下（与 `main-config.yaml` 同级）。
2. 在 `main-config.yaml` 里补上自己的 `proxies`，并按注释启用 `proxy-groups`。
3. `rule-providers` 用 `behavior: classical`，规则行写成 `DOMAIN-SUFFIX,域名` 即可，**不要在规则行里追加策略名**；策略写在 `rules:` 的 `RULE-SET,名称,策略` 上。
4. 策略名必须与主配置里引用的名字一致：`AdBlock`、`Finance-Bank`、`Crypto-UCard`、`AI`、`Dev`、`Google-Dev`、`Streaming`、`Gaming`、`X-Telegram`、`Social`、`Apple`、`PROXY`。
5. 含 IP 的分组有两个 rule-provider（域名 + IP），`rules:` 里域名那条在前、IP 那条在后。

### Surge
1. `surge/ruleset/` 与 `surge/main-config.conf` 放同一目录。
2. 把 `main-config.conf` 中 `[Rule]`、`[Proxy Group]` 段落合并进自己的配置文件。
3. 规则文件一行一条规则、不带策略，策略在 `[Rule]` 的 `RULE-SET, 路径, 策略` 上指定。
4. 规则文件也可以改写成远程 URL：`RULE-SET, https://your-host/AI.list, AI`。
5. 含 IP 的分组有两个 rule-set（域名 + IP），`[Rule]` 里域名那条在前、IP 那条在后。

### 修改规则的正确方式
改 `source_rules.txt`（按 `# group:` 分段，规则行同样只写 `类型,域名/IP`），然后重新生成 54 个规则文件：

```bash
python py/generate_rules.py          # 重新生成
python py/generate_rules.py --check  # 只校验，不写文件
```

不要直接手改 `clash/ruleset/` 和 `surge/ruleset/` 里的文件，生成脚本会覆盖它们。

生成脚本会做这些事：

- 按 `# group:` 分段把 `source_rules.txt` 渲染成 19 个 Clash YAML + 19 个 Surge LIST 的域名文件，外加 8 个分组的 IP 文件（Clash `*-ip.yaml` / Surge `*-IP.list`）
- 生成前校验规则格式（必须是 `类型,域名/IP`、类型合法、CIDR 合法、同组内不重复）
- `--check` 时比对已生成文件是否与源文件同步，并核对两个主配置里的 `RULE-SET` 策略、IP 文件引用与域名文件的先后顺序，以及本 README 对照表的条数

分组与策略的对应关系写在脚本的 `GROUPS` 表里（分组 → Clash 文件名 / Surge 文件名 / 策略名 / 头部注释），落到主配置的 `RULE-SET` 行上。仓库还带了一条 GitHub Actions 工作流（`.github/workflows/check-rules.yml`），每次推送都会跑 `--check`，防止规则文件与源文件脱节。

## 上游规则与自动同步

仓库里绝大部分规则来自公开上游项目，并且**每天自动同步一次**。上游清单写在 `py/upstream_sources.json`，同步脚本是 `py/sync_upstream.py`。

```bash
python py/sync_upstream.py            # 抓取上游并刷新 source_rules.txt 的托管区块
python py/sync_upstream.py --summary  # 只看各来源的规则条数
python py/sync_upstream.py --check    # 检查是否落后于上游（CI 用）
python py/sync_upstream.py --adopt    # 把手工规则交给上游接管（仅首次迁移用）
```

### 数据来源

| 来源 | 用到的内容 | 落到哪些组 |
|------|-----------|-----------|
| [v2fly/domain-list-community](https://github.com/v2fly/domain-list-community) | `data/` 下 40+ 个分类：`category-ai-!cn`、`category-ai-cn`、`google`、`apple`、`microsoft`、`tencent`、`youtube`、`netflix`、`disney`、`spotify`、`facebook`、`instagram`、`discord`、`reddit`、`twitter`、`telegram`、`github`、`docker`、`steam`、`epicgames`、`xbox`、`nintendo`、`riot`、`blizzard`、`ubisoft`、`onedrive`、`linkedin` 等 | 几乎所有组 |
| [SukkaW/Surge](https://github.com/SukkaW/Surge) | `Source/non_ip/`：`ai.conf`、`telegram.conf`、`microsoft.conf`、`apple_services.conf`、`apple_cn.conf` | AI、X/Telegram、Microsoft、Apple |
| [ACL4SSR/ACL4SSR](https://github.com/ACL4SSR/ACL4SSR) | `Clash/Providers/Ruleset/`：`AI`、`Google`、`GoogleFCM`、`GoogleCN`、`Apple`、`Microsoft`、`OneDrive`、`Netflix`、`DisneyPlus`、`YouTube`、`Spotify`、`Twitch`、`TikTok`、`Twitter`、`Telegram`、`Facebook`、`Instagram`、`Discord`、`Reddit`、`Steam`、`SteamCN`、`SteamRegionCheck`、`Epic`、`Xbox`、`Nintendo`、`Blizzard`、`Origin`、`Sony`、`Github`、`Docker`、`Developer`、`Wechat` | 几乎所有组 |
| [Aethersailor/Custom_OpenClash_Rules](https://github.com/Aethersailor/Custom_OpenClash_Rules) | `rule/Steam_CDN.list`（Steam 下载 CDN 直连） | CN-Other |
| [MetaCubeX/meta-rules-dat](https://github.com/MetaCubeX/meta-rules-dat) | — | 只发布 GeoIP/GeoSite 二进制库，无域名清单，未采用 |

### 工作方式

`source_rules.txt` 里每个组都有一段托管区块，由脚本整体重写：

```
# >>> upstream >>>
# 自动同步区块 —— 由 py/sync_upstream.py 生成，请勿手工编辑
DOMAIN-SUFFIX,openai.com
...
# <<< upstream <<<
```

- **手工规则优先**：任何组的托管区块里都不会出现与手工规则同名的域名，手工规则始终生效。
- **全局去重**：同一个域名如果被多个上游覆盖，按上文的优先级顺序只保留优先级最高的那个组。
- **排除清单**：清单里的 `exclude` 是正则黑名单，用于剔除遥测、广告、过宽的公共认证域和测试域名（Sentry、Datadog、Qualtrics、`auth0.com`、`intercom.io`、`cozetest*.cn` 等）。
- **上游变更会被采纳**：上游新增的域名自动出现；上游删除的域名也会随之消失（这些规则本来就托管在区块里）。

### 自动更新的工作流

`.github/workflows/sync-upstream.yml` 每天 UTC 03:00（以及手动触发）运行：

1. `python py/sync_upstream.py` 刷新托管区块
2. `python py/generate_rules.py` 重新生成 54 个规则文件并更新 README 对照表
3. `git commit` + `git push` —— 有变化才会提交

`.github/workflows/check-rules.yml` 在每次推送时校验生成文件与源文件是否同步。

## 各组说明

| 组 | 覆盖的应用 | 策略 | 备注 |
|---|-----------|------|------|
| `AI` | ChatGPT、Claude、Gemini、Copilot、Grok、Meta AI、Cursor、Windsurf、OpenRouter 等 | 代理 | |
| `CN-AI` | DeepSeek、豆包/Coze、智谱、Kimi、通义、文心、混元、元宝、MiniMax、秘塔 | 直连 | 海外入口（`qwen.ai`、`kimi.ai`）仍在 `AI` |
| `Dev` | GitHub、GitLab、npm、PyPI、Docker、Cloudflare、Vercel、Supabase | 代理 | |
| `Streaming` | YouTube、Netflix、Disney+、Spotify、Twitch、TikTok | 代理 | 优先于 `Google`，YouTube 相关域名归这里 |
| `Google` | Google 全家桶（搜索、Gmail、FCM、Play、Firebase、Scholar 等） | 代理 | 不含 AI 与 YouTube 专用域名 |
| `Gaming` | Steam、Epic、Xbox、PlayStation、Nintendo、Riot、暴雪、育碧、EA/Origin、GOG、itch.io | 代理 | Xbox/Game Pass 走这里而不是 `Microsoft` |
| `X-Telegram` | X/Twitter、Telegram | 代理 | 含 Telegram 官方 IP 段 |
| `Social` | Facebook、Instagram、WhatsApp、Threads、Discord、Reddit | 代理 | 原 `Meta` 组改名并扩容 |
| `Apple` | iCloud、iTunes、App Store、TV+、Music、Podcasts | Apple | 1700+ 条，来自 v2fly 的 Apple 全量清单 |
| `Microsoft` | Microsoft 365、OneDrive、Teams、Outlook、SharePoint、LinkedIn、Azure | 直连 | 游戏商店与 Game Pass 在 `Gaming` |
| `CN-Tencent` | 微信、QQ、腾讯云、腾讯游戏、腾讯音乐、DNSPod | 直连 | |
| `CN-Other` | 小红书、B站、快手、电商、出行、政务、Google 中国、Steam 国内 CDN | 直连 | |

## 与原始规则相比的修正

- 删除 `DOMAIN-SUFFIX,cn,DIRECT`（会误伤所有 `.cn`，且与 `GEOSITE,cn` 冗余）
- `googlesyndication.com` 整域拦截，替代 `pagead2` / `tpc` 两条
- `GitHub/npm/PyPI/Docker/Cloudflare/Vercel` 从 `Google-Dev` 拆出为 `Dev`
- `YouTube` 组改名 `Streaming`（实际含 Netflix/Twitch/TikTok/Spotify）
- 删除 `transferwise.com`（`wise.com` 已覆盖）
- `githubusercontent.com` 与 `github.com` 统一到 `Dev`
- 腾讯系的斗鱼、虎牙、酷狗、酷我移入 `CN-Tencent`；阿里系的飞书、夸克、UC、网盘、飞猪移入 `CN-Alibaba`
- AI 规则按"海外走代理 / 国内直连"拆成 `AI` + `CN-AI` 两组
- 新增 `Gaming`（Steam/Epic/Xbox 等）、`Microsoft`（OneDrive/Teams 等）两组
- `Meta` 组改名 `Social` 并扩容（加入 Discord、Reddit）
- 绝大部分规则改为从上游仓库自动同步，见「上游规则与自动同步」
- 全部规则行去掉了策略名，只保留 `类型,域名/IP`；`IP-CIDR` 行原本带的 `no-resolve`（54 条）也一并去掉，如需该行为请自行在网段后补 `,no-resolve`
- 域名规则与 IP/CIDR 规则拆到不同文件：IP 文件里现在只有网段，加 `no-resolve` 不会再误伤域名规则，可以放心在 `source_rules.txt` 的 IP 行上补第三个字段 `,no-resolve`

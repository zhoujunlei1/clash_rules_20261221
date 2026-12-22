# 分文件规则集说明

共 **20 个策略组 / 5799 条规则**（按应用拆成 **153 个应用**），Clash 与 Surge 两套格式，内容一一对应（同一分组、同一顺序）。
原始单文件整理版保留在 `source_rules.txt`（按 `# group:` / `# app:` 两级分段，便于以后增删后重新生成）。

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
├── source_rules.txt              # 整理后的原始规则（分组 + 应用两级注释，唯一真源）
├── clash/
│   ├── main-config.yaml          # 主配置示例：rule-providers + rules + 策略组注释
│   ├── app-providers.yaml        # 应用级 rule-provider 模板（复制需要的条目）
│   └── ruleset/                  # 分组级规则文件
│       ├── *.yaml                #   20 个域名规则文件 + 8 个 IP 规则文件（不含策略）
│       └── apps/                 #   应用级规则文件（每个应用一个，域名/IP 分开）
├── surge/
│   ├── main-config.conf          # Surge [Rule] / [Proxy Group] 片段
│   ├── app-rulesets.conf         # 应用级 RULE-SET 模板（复制需要的行）
│   └── ruleset/                  # 分组级规则文件
│       ├── *.list                #   20 个域名规则文件 + 8 个 IP 规则文件（不含策略）
│       └── apps/                 #   应用级规则文件（每个应用一个，域名/IP 分开）
└── py/
    ├── generate_rules.py         # 生成脚本：source_rules.txt → 380 个规则文件
    ├── sync_upstream.py          # 上游同步脚本：抓取上游并刷新托管区块
    ├── upstream_sources.json     # 上游清单 + 应用注册表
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

## 分组 + 应用 两级拆分

规则文件是**两级**结构：先按策略组（决定走哪条策略），再按应用（决定这条规则属于谁）。

```
clash/ruleset/google.yaml        # Google 组的全部域名规则
clash/ruleset/apps/google.yaml   # Google 通用 这个应用的域名规则
clash/ruleset/apps/gemini.yaml   # Google Gemini 这个应用的域名规则
```

- **分组文件**（`clash/ruleset/*.yaml`）：一个策略组一个文件，组内所有应用的规则合并而成。主配置引用的就是这些文件，20 个策略组的先后顺序 = 优先级顺序。
- **应用文件**（`clash/ruleset/apps/*.yaml`）：一个应用一个文件，只含这个应用自己的规则；域名和 IP 同样分开（`<key>.yaml` / `<key>-ip.yaml`）。
- **两者严格对应**：分组文件 = 该组所有应用文件按顺序拼起来的结果，逐条一致；`--check` 会强制校验，组里多出一条没归到应用的规则就会报错。
- **没有应用的组**：LAN、广告拦截、国内金融、境外金融、加密/U 卡、字节系、阿里系这 7 组是"分类"而不是"应用"，规则只留在分组文件里。

想给**单个应用**换策略时，从 `clash/app-providers.yaml`（Surge 用 `surge/app-rulesets.conf`）里复制对应条目到主配置，再引用 `app-<key>`：

```yaml
# clash/main-config.yaml → rule-providers 段
  app-openai:
    type: http
    behavior: classical
    format: yaml
    url: https://raw.githubusercontent.com/zhoujunlei1/clash_rules_20261221/main/clash/ruleset/apps/openai.yaml
    path: ./ruleset/apps/openai.yaml

# clash/main-config.yaml → rules 段（放在 ai 之前才能覆盖分组策略）
  - RULE-SET,app-openai,AI-Plus
```

Surge 对应写法（`surge/main-config.conf` → `[Rule]` 段）：

```
RULE-SET, ruleset/apps/openai.list, AI-Plus
```

应用规则集和它所属的分组规则集包含同一批域名：**把应用规则集放在分组规则集之前**，这个应用就走应用自己的策略；后面的分组规则集只兜住该组的其他应用。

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
| 8 | 直连例外 | `cn-direct.yaml` | — | `CN-Direct.list` | — | 69 | 0 | 69 | DIRECT |
| 9 | 开发 | `dev.yaml` | — | `Dev.list` | — | 110 | 0 | 110 | Dev |
| 10 | 流媒体 | `streaming.yaml` | `streaming-ip.yaml` | `Streaming.list` | `Streaming-IP.list` | 488 | 18 | 506 | Streaming |
| 11 | Google | `google.yaml` | `google-ip.yaml` | `Google.list` | `Google-IP.list` | 791 | 28 | 819 | Google-Dev |
| 12 | 游戏平台 | `gaming.yaml` | — | `Gaming.list` | — | 433 | 0 | 433 | Gaming |
| 13 | X/Telegram | `x-telegram.yaml` | `x-telegram-ip.yaml` | `X-Telegram.list` | `X-Telegram-IP.list` | 49 | 15 | 64 | X-Telegram |
| 14 | 社交平台 | `social.yaml` | `social-ip.yaml` | `Social.list` | `Social-IP.list` | 516 | 14 | 530 | Social |
| 15 | Apple | `apple.yaml` | `apple-ip.yaml` | `Apple.list` | `Apple-IP.list` | 1108 | 10 | 1118 | Apple |
| 16 | Microsoft | `microsoft.yaml` | — | `Microsoft.list` | — | 677 | 0 | 677 | DIRECT |
| 17 | 字节系 | `cn-bytedance.yaml` | — | `CN-ByteDance.list` | — | 47 | 0 | 47 | DIRECT |
| 18 | 腾讯系 | `cn-tencent.yaml` | `cn-tencent-ip.yaml` | `CN-Tencent.list` | `CN-Tencent-IP.list` | 640 | 9 | 649 | DIRECT |
| 19 | 阿里系 | `cn-alibaba.yaml` | — | `CN-Alibaba.list` | — | 37 | 0 | 37 | DIRECT |
| 20 | 其他国内 | `cn-other.yaml` | `cn-other-ip.yaml` | `CN-Other.list` | `CN-Other-IP.list` | 109 | 23 | 132 | DIRECT |

合计 5799 条。

表中「策略」是该分组的统一策略，写在主配置的 `RULE-SET` 行上；规则文件本身只含类型与域名/IP。

## 应用对照表

共 **153 个应用**，每个应用在 `clash/ruleset/apps/` 与 `surge/ruleset/apps/` 下各有一份同名文件（去掉扩展名就是 `<key>`，与 `py/upstream_sources.json` 里的 `apps` 注册表一一对应）。

| 应用 | 所属分组 | Clash 域名 | Clash IP | Surge 域名 | Surge IP | 域名 | IP | 合计 |
|------|---------|-----------|----------|-----------|----------|-----:|---:|-----:|
| AI 通用 | AI | `ai.yaml` | — | `ai.list` | — | 100 | 0 | 100 |
| OpenAI / ChatGPT | AI | `openai.yaml` | — | `openai.list` | — | 21 | 0 | 21 |
| Anthropic / Claude | AI | `anthropic.yaml` | — | `anthropic.list` | — | 19 | 0 | 19 |
| Google Gemini | AI | `gemini.yaml` | — | `gemini.list` | — | 59 | 0 | 59 |
| Google Code Assist | AI | `code-assist.yaml` | — | `code-assist.list` | — | 1 | 0 | 1 |
| Cursor | AI | `cursor.yaml` | — | `cursor.list` | — | 5 | 0 | 5 |
| GitHub Copilot | AI | `copilot.yaml` | — | `copilot.list` | — | 5 | 0 | 5 |
| Perplexity | AI | `perplexity.yaml` | — | `perplexity.list` | — | 5 | 0 | 5 |
| Poe | AI | `poe.yaml` | — | `poe.list` | — | 2 | 0 | 2 |
| Groq | AI | `groq.yaml` | — | `groq.list` | — | 1 | 0 | 1 |
| xAI / Grok | AI | `xai.yaml` | — | `xai.list` | — | 5 | 0 | 5 |
| Hugging Face | AI | `huggingface.yaml` | — | `huggingface.list` | — | 3 | 0 | 3 |
| JetBrains AI | AI | `jetbrains-ai.yaml` | — | `jetbrains-ai.list` | — | 3 | 0 | 3 |
| Windsurf | AI | `windsurf.yaml` | — | `windsurf.list` | — | 4 | 0 | 4 |
| Manus | AI | `manus.yaml` | — | `manus.list` | — | 2 | 0 | 2 |
| ElevenLabs | AI | `elevenlabs.yaml` | — | `elevenlabs.list` | — | 3 | 0 | 3 |
| Cerebras | AI | `cerebras.yaml` | — | `cerebras.list` | — | 1 | 0 | 1 |
| Meta AI | AI | `meta-ai.yaml` | — | `meta-ai.list` | — | 8 | 0 | 8 |
| ComfyUI | AI | `comfy.yaml` | — | `comfy.list` | — | 3 | 0 | 3 |
| 字节 AI（海外入口） | AI | `bytedance-ai.yaml` | — | `bytedance-ai.list` | — | 7 | 0 | 7 |
| Runway | AI | `runway.yaml` | — | `runway.list` | — | 1 | 0 | 1 |
| Notion AI | AI | `notion.yaml` | — | `notion.list` | — | 2 | 0 | 2 |
| Apple 私密代理 | AI | `apple-relay.yaml` | — | `apple-relay.list` | — | 3 | 0 | 3 |
| 国内 AI 通用 | 国内 AI | `cn-ai.yaml` | — | `cn-ai.list` | — | 88 | 0 | 88 |
| DeepSeek | 国内 AI | `deepseek.yaml` | — | `deepseek.list` | — | 2 | 0 | 2 |
| 豆包 / Coze | 国内 AI | `doubao.yaml` | — | `doubao.list` | — | 18 | 0 | 18 |
| 小米 MiMo | 国内 AI | `xiaomi-ai.yaml` | — | `xiaomi-ai.list` | — | 5 | 0 | 5 |
| Trae | 国内 AI | `trae.yaml` | — | `trae.list` | — | 7 | 0 | 7 |
| Google 中国 | 直连例外 | `google-cn.yaml` | — | `google-cn.list` | — | 48 | 0 | 48 |
| Steam 国内 | 直连例外 | `steam-cn.yaml` | — | `steam-cn.list` | — | 16 | 0 | 16 |
| Windows 更新 | 直连例外 | `microsoft-update.yaml` | — | `microsoft-update.list` | — | 5 | 0 | 5 |
| GitHub | 开发 | `github.yaml` | — | `github.list` | — | 55 | 0 | 55 |
| npm / npmjs | 开发 | `npm.yaml` | — | `npm.list` | — | 3 | 0 | 3 |
| Docker | 开发 | `docker.yaml` | — | `docker.list` | — | 10 | 0 | 10 |
| 开发者平台 | 开发 | `developer.yaml` | — | `developer.list` | — | 21 | 0 | 21 |
| Go 语言 | 开发 | `golang.yaml` | — | `golang.list` | — | 9 | 0 | 9 |
| PyPI | 开发 | `pypi.yaml` | — | `pypi.list` | — | 1 | 0 | 1 |
| Cloudflare | 开发 | `cloudflare.yaml` | — | `cloudflare.list` | — | 3 | 0 | 3 |
| Vercel | 开发 | `vercel.yaml` | — | `vercel.list` | — | 1 | 0 | 1 |
| Supabase | 开发 | `supabase.yaml` | — | `supabase.list` | — | 2 | 0 | 2 |
| Homebrew | 开发 | `homebrew.yaml` | — | `homebrew.list` | — | 1 | 0 | 1 |
| Swift | 开发 | `swift.yaml` | — | `swift.list` | — | 4 | 0 | 4 |
| YouTube | 流媒体 | `youtube.yaml` | — | `youtube.list` | — | 180 | 0 | 180 |
| YouTube Music | 流媒体 | `youtube-music.yaml` | — | `youtube-music.list` | — | 1 | 0 | 1 |
| Netflix | 流媒体 | `netflix.yaml` | `netflix-ip.yaml` | `netflix.list` | `netflix-IP.list` | 27 | 18 | 45 |
| Disney+ | 流媒体 | `disney.yaml` | — | `disney.list` | — | 147 | 0 | 147 |
| ABC | 流媒体 | `abc.yaml` | — | `abc.list` | — | 4 | 0 | 4 |
| BAMTECH | 流媒体 | `bamtech.yaml` | — | `bamtech.list` | — | 3 | 0 | 3 |
| ESPN | 流媒体 | `espn.yaml` | — | `espn.list` | — | 11 | 0 | 11 |
| Hotstar | 流媒体 | `hotstar.yaml` | — | `hotstar.list` | — | 5 | 0 | 5 |
| Hulu | 流媒体 | `hulu.yaml` | — | `hulu.list` | — | 48 | 0 | 48 |
| Marvel | 流媒体 | `marvel.yaml` | — | `marvel.list` | — | 10 | 0 | 10 |
| National Geographic | 流媒体 | `nationalgeographic.yaml` | — | `nationalgeographic.list` | — | 4 | 0 | 4 |
| Star+ | 流媒体 | `starplus.yaml` | — | `starplus.list` | — | 6 | 0 | 6 |
| Spotify | 流媒体 | `spotify.yaml` | — | `spotify.list` | — | 26 | 0 | 26 |
| Twitch | 流媒体 | `twitch.yaml` | — | `twitch.list` | — | 7 | 0 | 7 |
| TikTok | 流媒体 | `tiktok.yaml` | — | `tiktok.list` | — | 9 | 0 | 9 |
| Google 通用 | Google | `google.yaml` | `google-ip.yaml` | `google.list` | `google-IP.list` | 673 | 2 | 675 |
| Google FCM | Google | `google-fcm.yaml` | `google-fcm-ip.yaml` | `google-fcm.list` | `google-fcm-IP.list` | 12 | 26 | 38 |
| Google Play | Google | `google-play.yaml` | — | `google-play.list` | — | 8 | 0 | 8 |
| Google Scholar | Google | `google-scholar.yaml` | — | `google-scholar.list` | — | 76 | 0 | 76 |
| Firebase | Google | `firebase.yaml` | — | `firebase.list` | — | 18 | 0 | 18 |
| Kaggle | Google | `kaggle.yaml` | — | `kaggle.list` | — | 4 | 0 | 4 |
| Steam | 游戏平台 | `steam.yaml` | — | `steam.list` | — | 69 | 0 | 69 |
| Epic Games | 游戏平台 | `epicgames.yaml` | — | `epicgames.list` | — | 32 | 0 | 32 |
| Epic 浏览器 | 游戏平台 | `epic-browser.yaml` | — | `epic-browser.list` | — | 1 | 0 | 1 |
| Xbox / Game Pass | 游戏平台 | `xbox.yaml` | — | `xbox.list` | — | 38 | 0 | 38 |
| Bethesda | 游戏平台 | `bethesda.yaml` | — | `bethesda.list` | — | 6 | 0 | 6 |
| PlayStation | 游戏平台 | `playstation.yaml` | — | `playstation.list` | — | 6 | 0 | 6 |
| Nintendo | 游戏平台 | `nintendo.yaml` | — | `nintendo.list` | — | 127 | 0 | 127 |
| Riot | 游戏平台 | `riot.yaml` | — | `riot.list` | — | 76 | 0 | 76 |
| 暴雪 | 游戏平台 | `blizzard.yaml` | — | `blizzard.list` | — | 26 | 0 | 26 |
| 育碧 | 游戏平台 | `ubisoft.yaml` | — | `ubisoft.list` | — | 31 | 0 | 31 |
| GOG | 游戏平台 | `gog.yaml` | — | `gog.list` | — | 7 | 0 | 7 |
| itch.io | 游戏平台 | `itchio.yaml` | — | `itchio.list` | — | 2 | 0 | 2 |
| EA / Origin | 游戏平台 | `origin.yaml` | — | `origin.list` | — | 12 | 0 | 12 |
| X / Twitter | X/Telegram | `twitter.yaml` | — | `twitter.list` | — | 26 | 0 | 26 |
| Telegram | X/Telegram | `telegram.yaml` | `telegram-ip.yaml` | `telegram.list` | `telegram-IP.list` | 23 | 15 | 38 |
| Facebook | 社交平台 | `facebook.yaml` | `facebook-ip.yaml` | `facebook.list` | `facebook-IP.list` | 396 | 14 | 410 |
| Meta 平台 | 社交平台 | `meta.yaml` | — | `meta.list` | — | 2 | 0 | 2 |
| Instagram | 社交平台 | `instagram.yaml` | — | `instagram.list` | — | 74 | 0 | 74 |
| Threads | 社交平台 | `threads.yaml` | — | `threads.list` | — | 2 | 0 | 2 |
| WhatsApp | 社交平台 | `whatsapp.yaml` | — | `whatsapp.list` | — | 2 | 0 | 2 |
| Discord | 社交平台 | `discord.yaml` | — | `discord.list` | — | 28 | 0 | 28 |
| Reddit | 社交平台 | `reddit.yaml` | — | `reddit.list` | — | 12 | 0 | 12 |
| Apple 通用 | Apple | `apple.yaml` | `apple-ip.yaml` | `apple.list` | `apple-IP.list` | 894 | 10 | 904 |
| iCloud | Apple | `icloud.yaml` | — | `icloud.list` | — | 56 | 0 | 56 |
| iTunes / App Store | Apple | `itunes.yaml` | — | `itunes.list` | — | 98 | 0 | 98 |
| Apple Music | Apple | `apple-music.yaml` | — | `apple-music.list` | — | 18 | 0 | 18 |
| Apple TV+ | Apple | `apple-tvplus.yaml` | — | `apple-tvplus.list` | — | 8 | 0 | 8 |
| Apple Podcasts | Apple | `apple-podcasts.yaml` | — | `apple-podcasts.list` | — | 3 | 0 | 3 |
| Apple 更新 | Apple | `apple-update.yaml` | — | `apple-update.list` | — | 21 | 0 | 21 |
| Apple News | Apple | `apple-news.yaml` | — | `apple-news.list` | — | 2 | 0 | 2 |
| Beats | Apple | `beats.yaml` | — | `beats.list` | — | 3 | 0 | 3 |
| Apple 中国 | Apple | `apple-cn.yaml` | — | `apple-cn.list` | — | 5 | 0 | 5 |
| Microsoft 通用 | Microsoft | `microsoft.yaml` | — | `microsoft.list` | — | 496 | 0 | 496 |
| OneDrive | Microsoft | `onedrive.yaml` | — | `onedrive.list` | — | 18 | 0 | 18 |
| Azure | Microsoft | `azure.yaml` | — | `azure.list` | — | 151 | 0 | 151 |
| LinkedIn | Microsoft | `linkedin.yaml` | — | `linkedin.list` | — | 12 | 0 | 12 |
| 腾讯通用 | 腾讯系 | `tencent.yaml` | — | `tencent.list` | — | 101 | 0 | 101 |
| 微信 | 腾讯系 | `wechat.yaml` | `wechat-ip.yaml` | `wechat.list` | `wechat-IP.list` | 4 | 9 | 13 |
| 腾讯游戏 | 腾讯系 | `tencent-games.yaml` | — | `tencent-games.list` | — | 87 | 0 | 87 |
| 腾讯音乐 | 腾讯系 | `tencent-music.yaml` | — | `tencent-music.list` | — | 11 | 0 | 11 |
| 酷狗音乐 | 腾讯系 | `kugou.yaml` | — | `kugou.list` | — | 16 | 0 | 16 |
| 酷我音乐 | 腾讯系 | `kuwo.yaml` | — | `kuwo.list` | — | 3 | 0 | 3 |
| 喜马拉雅 | 腾讯系 | `ximalaya.yaml` | — | `ximalaya.list` | — | 2 | 0 | 2 |
| 腾讯云 | 腾讯系 | `qcloud.yaml` | — | `qcloud.list` | — | 340 | 0 | 340 |
| 搜狗 | 腾讯系 | `sogou.yaml` | — | `sogou.list` | — | 32 | 0 | 32 |
| DNSPod | 腾讯系 | `dnspod.yaml` | — | `dnspod.list` | — | 14 | 0 | 14 |
| Discuz | 腾讯系 | `discuz.yaml` | — | `discuz.list` | — | 3 | 0 | 3 |
| 阅文 | 腾讯系 | `yuewen.yaml` | — | `yuewen.list` | — | 22 | 0 | 22 |
| 斗鱼 | 腾讯系 | `douyu.yaml` | — | `douyu.list` | — | 3 | 0 | 3 |
| 虎牙 | 腾讯系 | `huya.yaml` | — | `huya.list` | — | 2 | 0 | 2 |
| Steam CDN | 其他国内 | `steam-cdn.yaml` | `steam-cdn-ip.yaml` | `steam-cdn.list` | `steam-cdn-IP.list` | 2 | 23 | 25 |
| 小红书 | 其他国内 | `xiaohongshu.yaml` | — | `xiaohongshu.list` | — | 2 | 0 | 2 |
| 哔哩哔哩 | 其他国内 | `bilibili.yaml` | — | `bilibili.list` | — | 5 | 0 | 5 |
| 快手 | 其他国内 | `kuaishou.yaml` | — | `kuaishou.list` | — | 10 | 0 | 10 |
| 拼多多 | 其他国内 | `pinduoduo.yaml` | — | `pinduoduo.list` | — | 3 | 0 | 3 |
| 京东 | 其他国内 | `jd.yaml` | — | `jd.list` | — | 2 | 0 | 2 |
| 美团 | 其他国内 | `meituan.yaml` | — | `meituan.list` | — | 4 | 0 | 4 |
| 百度 | 其他国内 | `baidu.yaml` | — | `baidu.list` | — | 7 | 0 | 7 |
| 微博 | 其他国内 | `weibo.yaml` | — | `weibo.list` | — | 3 | 0 | 3 |
| 知乎 | 其他国内 | `zhihu.yaml` | — | `zhihu.list` | — | 2 | 0 | 2 |
| 爱奇艺 | 其他国内 | `iqiyi.yaml` | — | `iqiyi.list` | — | 2 | 0 | 2 |
| 芒果 TV | 其他国内 | `mgtv.yaml` | — | `mgtv.list` | — | 1 | 0 | 1 |
| 网易 | 其他国内 | `netease.yaml` | — | `netease.list` | — | 3 | 0 | 3 |
| 小米 | 其他国内 | `xiaomi.yaml` | — | `xiaomi.list` | — | 3 | 0 | 3 |
| 华为 | 其他国内 | `huawei.yaml` | — | `huawei.list` | — | 9 | 0 | 9 |
| 七牛云 | 其他国内 | `qiniu.yaml` | — | `qiniu.list` | — | 2 | 0 | 2 |
| 又拍云 | 其他国内 | `upyun.yaml` | — | `upyun.list` | — | 4 | 0 | 4 |
| 中国移动 | 其他国内 | `chinamobile.yaml` | — | `chinamobile.list` | — | 5 | 0 | 5 |
| 中国电信 | 其他国内 | `chinatelecom.yaml` | — | `chinatelecom.list` | — | 2 | 0 | 2 |
| 讯飞 | 其他国内 | `xfyun.yaml` | — | `xfyun.list` | — | 1 | 0 | 1 |
| 滴滴 | 其他国内 | `didi.yaml` | — | `didi.list` | — | 3 | 0 | 3 |
| 携程 | 其他国内 | `ctrip.yaml` | — | `ctrip.list` | — | 4 | 0 | 4 |
| 哈啰 | 其他国内 | `hellobike.yaml` | — | `hellobike.list` | — | 1 | 0 | 1 |
| 顺丰 | 其他国内 | `sf-express.yaml` | — | `sf-express.list` | — | 1 | 0 | 1 |
| 中通 | 其他国内 | `zto.yaml` | — | `zto.list` | — | 1 | 0 | 1 |
| 圆通 | 其他国内 | `yto.yaml` | — | `yto.list` | — | 1 | 0 | 1 |
| 申通 | 其他国内 | `sto.yaml` | — | `sto.list` | — | 1 | 0 | 1 |
| 韵达 | 其他国内 | `yunda.yaml` | — | `yunda.list` | — | 1 | 0 | 1 |
| 网盘 | 其他国内 | `netdisk.yaml` | — | `netdisk.list` | — | 3 | 0 | 3 |
| 豆瓣 | 其他国内 | `douban.yaml` | — | `douban.list` | — | 2 | 0 | 2 |
| WPS / 金山 | 其他国内 | `wps.yaml` | — | `wps.list` | — | 4 | 0 | 4 |
| 语雀 | 其他国内 | `yuque.yaml` | — | `yuque.list` | — | 1 | 0 | 1 |
| 米家 | 其他国内 | `mijia.yaml` | — | `mijia.list` | — | 4 | 0 | 4 |
| 涂鸦智能 | 其他国内 | `tuya.yaml` | — | `tuya.list` | — | 2 | 0 | 2 |
| OPPO | 其他国内 | `oppo.yaml` | — | `oppo.list` | — | 3 | 0 | 3 |
| vivo | 其他国内 | `vivo.yaml` | — | `vivo.list` | — | 1 | 0 | 1 |
| 荣耀 | 其他国内 | `hihonor.yaml` | — | `hihonor.list` | — | 1 | 0 | 1 |
| 政务 | 其他国内 | `gov.yaml` | — | `gov.list` | — | 1 | 0 | 1 |
| 铁路 12306 | 其他国内 | `12306.yaml` | — | `12306.list` | — | 1 | 0 | 1 |
| 国家税务总局 | 其他国内 | `chinatax.yaml` | — | `chinatax.list` | — | 1 | 0 | 1 |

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
改 `source_rules.txt`（按 `# group:` / `# app:` 分段，规则行同样只写 `类型,域名/IP`），然后重新生成 380 个规则文件：

```bash
python py/generate_rules.py          # 重新生成
python py/generate_rules.py --check  # 只校验，不写文件
```

不要直接手改 `clash/ruleset/` 和 `surge/ruleset/` 里的文件，生成脚本会覆盖它们。

生成脚本会做这些事：

- 按 `# group:` 分段把 `source_rules.txt` 渲染成 20 个 Clash YAML + 20 个 Surge LIST 的域名文件，外加 8 个分组的 IP 文件（Clash `*-ip.yaml` / Surge `*-IP.list`）
- 按 `# app:` 分段再渲染一层应用级规则文件（`clash/ruleset/apps/*.yaml`、`surge/ruleset/apps/*.list`），并生成 `clash/app-providers.yaml` 与 `surge/app-rulesets.conf` 两个模板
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

`source_rules.txt` 里每个应用各有一段托管区块，由脚本整体重写：

```
# >>> upstream >>>
# 自动同步区块 —— 由 py/sync_upstream.py 生成，请勿手工编辑
DOMAIN-SUFFIX,openai.com
...
# <<< upstream <<<
```

- **手工规则优先**：任何应用的托管区块里都不会出现与手工规则同名的域名，手工规则始终生效。
- **全局去重**：同一个域名如果被多个上游覆盖，按上文的优先级顺序只保留优先级最高的那个组；跨组命中后，该域名只归最高优先级那个组里的那个应用。
- **排除清单**：清单里的 `exclude` 是正则黑名单，用于剔除遥测、广告、过宽的公共认证域和测试域名（Sentry、Datadog、Qualtrics、`auth0.com`、`intercom.io`、`cozetest*.cn` 等）。
- **上游变更会被采纳**：上游新增的域名自动出现；上游删除的域名也会随之消失（这些规则本来就托管在区块里）。

### 自动更新的工作流

`.github/workflows/sync-upstream.yml` 每天 UTC 03:00（以及手动触发）运行：

1. `python py/sync_upstream.py` 刷新托管区块
2. `python py/generate_rules.py` 重新生成 380 个规则文件并更新 README 对照表
3. `git commit` + `git push` —— 有变化才会提交

`.github/workflows/check-rules.yml` 在每次推送时校验生成文件与源文件是否同步。

## 各组说明

| 组 | 覆盖的应用 | 策略 | 备注 |
|---|-----------|------|------|
| `AI` | ChatGPT、Claude、Gemini、Copilot、Grok、Meta AI、Cursor、Windsurf、OpenRouter 等 | 代理 | |
| `CN-AI` | DeepSeek、豆包/Coze、智谱、Kimi、通义、文心、混元、元宝、MiniMax、秘塔 | 直连 | 海外入口（`qwen.ai`、`kimi.ai`）仍在 `AI` |
| `CN-Direct` | Google 中国、Steam 中国 CDN、Windows 更新 | 直连 | 优先级高于同名海外组，避免 `akadns.net`、`steampowered.com` 这类父域把国内直连域名吞掉 |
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
- 全部规则行去掉了策略名，只保留 `类型,域名/IP` 两个字段；`IP-CIDR` 行原本带的 `no-resolve`（54 条）也一并去掉
- 域名规则与 IP/CIDR 规则拆到不同文件，IP 文件里只有网段，`no-resolve` 不加

## 许可

本仓库的规则整理与生成脚本以 MIT 许可证发布，见 [LICENSE](LICENSE)。上游规则版权归各自仓库所有。

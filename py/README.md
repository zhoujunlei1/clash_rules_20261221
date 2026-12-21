# py

规则集生成工具。`source_rules.txt` 是唯一真源，本目录下的脚本负责把它渲染成
16 个 Clash 规则集（`clash/ruleset/*.yaml`）和 16 个 Surge 规则集（`surge/ruleset/*.list`）。

## 用法

```bash
# 重新生成 32 个规则文件
python py/generate_rules.py

# 只校验不写文件（CI 用；不一致时退出码为 1）
python py/generate_rules.py --check

# 额外生成 .mrs 二进制规则集（需要 PATH 里有 mihomo）
python py/generate_rules.py --mrs
```

## 分组映射表

脚本里的 `GROUPS` 是一张对照表，描述每个分组该生成哪些文件、以及该分组在主配置里
对应哪个策略：

| 字段 | 含义 |
|------|------|
| `name` | `source_rules.txt` 里的 `# group:` 名称 |
| `clash` | `clash/ruleset/<clash>.yaml` |
| `surge` | `surge/ruleset/<surge>.list` |
| `policy` | 该分组在主配置 `RULE-SET` 行上使用的策略名 |
| `title` / `subtitle` | 生成文件的头两行注释 |

规则行里不含策略，策略只在这里声明一次，由主配置的 `RULE-SET,名称,策略` 引用。

## `--check` 校验的内容

1. 32 个规则文件与 `source_rules.txt` 渲染结果是否逐字节一致
2. `clash/main-config.yaml` 与 `surge/main-config.conf` 里每个分组的 `RULE-SET` 策略
   是否与 `GROUPS` 表一致，有无多余或缺失的引用
3. 根目录 README 对照表里的条数是否与源文件一致

另外，脚本在生成前会拒绝这些输入：规则行不是 `TYPE,VALUE`、未知规则类型、
非法 CIDR、同一分组内重复规则、出现未登记的分组名。

## 关于 `.mrs`

`.mrs` 是 Mihomo 的二进制规则集格式，需要 `mihomo` 可执行文件：

```bash
mihomo convert-ruleset classical yaml clash/ruleset/ai.yaml clash/ruleset/ai.mrs
```

脚本用 `--mrs` 批量调用这条命令；PATH 里找不到 `mihomo` 时会直接报错退出，
不会写出半成品文件。

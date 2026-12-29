# 任意画师集：解析、归一化、选人

> 核心：**用户给什么就用什么**；不内置库、不补画师、不改名、不编权重；歧义先报。

## 1. 文件与工具

```bash
python tools/artist_set.py "<file>" --report
python tools/artist_set.py "<file>" --json --out artists.normalized.json
```

支持：
- `.docx`：段落 + 表格（按文档顺序）
- `.xlsx`：所有 sheet；自动识别表头（artist/name/画师/author、weight/权重、group/组/风格、note/备注）
- `.txt` / `.md`：逐行 / 表格
- `.csv`：表头或两列
- `.json`：数组或 `{artists:[...]}`

不支持：`.doc`、`.xls` 旧二进制、截图、图片；请用户转存为 docx/xlsx/txt/csv。  
若运行环境不能执行 Python：可让 AI 直接读 docx/xlsx（若其支持），否则请用户导出 txt/csv；不要猜。

## 编号画风组：以条目为准

有章节、编号标题、例图、Noob2 串和「画师串 N 位 ｜ 例图 M 张」尾注的 DOCX 不是散名单。为每个用户指定的库单独选择本地索引路径。以下在仓库根目录运行，目录先建好，编号仅演示用法：

```sh
python tools/artist_set.py "library.docx" --index .nai5-local/library.json
python tools/artist_set.py "library.docx" --index .nai5-local/library.json --section "笔触" --sample 3
python tools/artist_set.py "library.docx" --index .nai5-local/library.json --ids 0001,0002 --images .nai5-local/preview
python tools/check_tags.py --set .nai5-local/library.json --groups 0001,0002 --file prompts/current_tags.md --series
```

`--sample` 无放回抽取，`--section` 按分类子串缩小范围。`--ids` 按指定顺序查询，不与抽取混用；`--images` 必须搭配编号或抽取数量，避免整库解包。候选的 `nai5` 只含画师串；遇到无效画师不交付截短版。

每轮首次使用源文档时用 `--index` 检查缓存，后续直接查索引。换库、手改索引或保留时间戳替换同大小文件时，换新索引与记录路径。私人资料留在 `.nai5-local/`，不提交、不分发。

### 快速生产

```sh
python tools/artist_set.py .nai5-local/library.json --notes .nai5-local/styles.json --find "轮廓"
python tools/artist_set.py .nai5-local/library.json --notes .nai5-local/styles.json --record 0001 --evidence "所看例图编号" --traits "实际观察" --fit "适配判断" --risk "局限"
python tools/check_tags.py --set .nai5-local/library.json --file .nai5-local/draft.md --assemble .nai5-local/final.md --series
```

记录命令是格式示意，勿写入占位文字。按组更新所给字段，未给字段保留；`--feedback` 只记真实出图反馈，勿把整批评价归给单组。检索按子串匹配编号、分类及各字段。记录绑定源路径、大小、修改时间和索引版本。复用时区分既有观察与本轮亲看，没看过的图不描述细节。

内部稿每套在 `Base Prompt:` 前独占一行写 `Artist Group: 0001`。使用普通或 text 围栏，Base 从可选的 `anime illustration,` 和人数开始，不带画师。装配后移除组号行，只插入原组画师，校验通过才新建成稿，不覆盖已有文件。

- `entries` 中的编号、原串、组内画师和图片属于同一条目。顶层 `artists` 仅供查名，**不得**用其权重覆盖组内权重。下面散名单的合并、钳制和人数建议不适用于整组。
- 对照 `prompt` 与 `issues`。只有明确的 `@name`、`[@name::权重]` 是画师；未标注的加权词留作原文，不猜身份。尾注相符只能证明数量，不证明拼写正确。残缺、混入年份或顺序不清时回查原条目；指定组无法确认就指出问题，不暗换组合。零画师条目不补人。
- 先看 `blocked` 再看 `nai5`。前者为真，代表计数不符、语法残缺等使画师串不可靠，不能把空串当成零画师通过。单纯缺图不否定画师身份，但不能假称观察过画风。旧索引先用源文档重建。
- 只取可确认的画师串，不复制整条风格提示。按原组交付时 `--groups` 每张对应一个编号；用户授权拆组、调权时改用名单校验，不声称原组一致。刻意对照去掉 `--series`。

## 2. 散名单规范记录

```json
{"name":"示例画师A","weight":0.8,"group":"厚涂","order":1,"raw":"[@示例画师A::0.8]","source":"set.xlsx"}
```

- `name` 原样（大小写、括号、连字符、别名）；重复 name 合并（权重冲突报歧义）。
- `weight` 无则 1.0；有则保留；钳制 0.1–2.0；异常（0、负、>2、非数字）报出。
- `group` 有则保留（厚涂/渐变/风格化/笔触/…）；没有留空。
- `raw` 保留原片段，便于核对。

## 3. 识别规则（优先级）

1. **表格/表头**：有 `artist/name/画师/作者` 列→ name；`weight/权重`→ weight；`group/组/风格`→ group。
2. **带权 prompt token**：
   - `[@name::0.8]`、`@name`
   - `0.8::artist:name::`、`artist:name`
   - `(name:0.8)`、`name::0.8`（少见）
3. **纯名单**：每行一个 name（忽略空行/注释 `#`）。
4. **完整 prompt 行**（如 Noob2/旧库）：只抽画师 token；不把其质量词/画风栈/场景/角色搬走；`@` 是旧写法，转写后不原样发。
5. 同一行多画师时逐个提取；无法确认边界的标 `ambiguous`，不要静默猜。

## 4. 转写为 NAI5

| 原输入 | v1 输出 |
|---|---|
| `@name` | `artist:name` |
| `artist:name` | `artist:name` |
| `[@name::0.8]` | `0.8::artist:name::` |
| `0.8::artist:name::` | 原样 |
| `(name:0.8)` | `0.8::artist:name::` |
| 纯 `name` / 无权重 | `artist:name` |

- `artist:` 前缀来自 V4.5 Full 的社区/旧说明；V5 仍待实测；v1 用它作为统一转写。
- **不**使用 `<artists>`、`[[[`、`@` 作为画师语法；`@` 在 NAI5 是 Prompt Chunk 引用。
- 画师集里若原本带 Noob2/旧模型权重：保留原值，但提示“V5 再现度与权重响应可能不同，可能需 0.7–0.9 重调”。
- 不把质量词（`best quality` 等）或平台词当画师；画师串只来自用户提供的集合，不从其他来源补齐。

### 数字结尾的画师名（必查）

NAI5 会把紧贴 `::` 的数字当成权重值：`0.85::artist:dishwasher1910::` 会触发 **“emphasis value is extremely high / 1910::”**。

- 带权：`0.85::artist:dishwasher1910, ::`（在闭合 `::` 前加逗号/空格；不要写 `1910::`）。
- 无权：`artist:dishwasher1910,` 后面本来就是逗号，安全。
- 看最后一个字符：`sample7` 以数字结尾，`sample (studio7)` 以右括号结尾，后者不需要额外逗号。

## 5. 先决定画师与画面的关系

- **用户给完整组合、要求抽串**：按原条目抽，保留内部顺序、名字和权重。核对原始行，不能把去重后的全库当成原组合。抽到后若有分类、说明或可见例图，从线条、色块、材质中选一项为构图服务；不要把例图的角色和场景也搬来。
- **用户先定画面**：从最重要的视觉需求倒推选组。例如需要清楚衣装轮廓时，找有清晰边缘依据的例图；没有依据就报告未知，不从名字猜风格。随机与按风格挑选要如实区分。
- **用户做对照**：固定角色、机位、光色与生成 seed。只改变被测画师，不额外补通用线稿、厚涂或滤镜词。没有实图不声称某位画师一定负责某个效果。

### 选完后，用画面检验匹配

看同组不同例图里反复出现的处理，区分画法与恰好画到的题材。只有一张例图时，把判断当假设。比如人物背后恰好都是夜景，不足以证明组合擅长暗部；更有用的是观察深色衣领和头发相接时边界是否仍然清楚。

回到本张最要紧的地方：若靠微表情成立，而例图主要靠大轮廓传神，可拉近或改用肩颈姿态；若用户锁定了远景和细腻表情，优先另找组合或说明取舍。若原设计本就适合，不必刻意改词。候选是为解决具体问题而比较，不为每张分配不同分类。

### 从散名单选人

1. 用户点名：只用点名且在集合内的；不在则报告并问。
2. 有 group/风格标签：按主题选同组 2–4 位。
3. 无标签：取顺序前 2–3 位，或问用户；报告“无风格信息”。
4. 默认 2–4 位；不 6+ 薄权重拼盘；少于 2 用现有；0 位禁写 artist。
5. 全等权或保留原权；**不要自己加/改权重**（除非用户要求）。
6. A/B：B0 删 artist 行；B1 主画师；B2 原组合；同 seed。不能拿不同角色/场景的图归因 artist。

## 6. 解析报告模板

```
格式=xlsx · 识别 42 条 · 带权重 18 条 · 组=[厚涂, 渐变] · 示例: 示例画师A(0.8), 示例画师B(1.0)
歧义 2 条：第 12 行（括号未闭合）；第 19 行（权重 3.5 超范围，将按 2.0 钳制）
选择：厚涂组 [示例画师A, 示例画师C, 示例画师F]（用户指定/风格匹配/前序）
```

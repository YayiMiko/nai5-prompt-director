# NAI5 / NovelAI Diffusion V5 Full：tag 语法与设置

> 截至 2026-12-21 的官方资料 + 社区经验。官方：docs.novelai.net、blognew.novelai.net；社区：5ch Wiki、NGA、工具文档等（见 `../docs/SOURCES.md`）。  
> v1.0 只写纯 tag；自然语言/参考图/编辑留 v2/v3。

## 1. 模型与容量（官方）

- **V5 Full**：base prompt 约 1,471 effective tokens；V5 Curated 约 703。
- 文字渲染：V5 Full 约 750 字符（含空格/换行）；Curated 约 374；官方两页有 tokens/characters 口径差异，按字符保守预算。
- 多角色：V5 最多 22 人 + 自由位置；**v1 只做单角色**。
- 文字语言：V5 支持英/日/中；训练主项英/日。
- V5 发布 2026-08-20 UTC（08-21 JST）；与 V4.5 行为差异大，不混用旧参数结论。

## 2. v1.0 设置

| 项 | 值 |
|---|---|
| Model | V5 Full |
| Size | 832×1216（全身可 896×1536） |
| Steps | 23（官方默认/社区起点；28 是 Opus 免费上限，不是画质最优） |
| Guidance | 5.6（官方 V3+ 建议 5–6） |
| Sampler | Euler Ancestral（社区/工具常见；可 A/B Euler） |
| Seed | 固定并记录 |
| Quality Tags | 无字 ON；有字 OFF；**不手写质量词** |
| UC | Light（V5 Full）；默认不手写 |
| 输出 | 纯 tag（Base + Character 1） |

## 3. Quality Tags（官方）

- 默认开；V5 Full 标准档会自动加：`very aesthetic, masterpiece, no text`；轻量档：`very aesthetic, amazing quality, no text`。
- v1 不手写质量词；依赖开关。想显式写质量词时，必须关掉 Quality Tags（v0.1 旧实验；不是本版默认）。
- 有字：关闭 Quality Tags；`no text` 可能压短字。
- 社区反馈：`very aesthetic` / `masterpiece` 可能把画风拉成模板/统一脸；若角色变“标准脸”，可 A/B 关掉 Quality Tags，但不要手写一堆质量词替代。
- 不要写 `best quality`、`masterpiece`、`very aesthetic`、`year 2026`、`highres` 等作为额外质量/年份 tag（v1 规则）。

## 4. 画师 / artist

- v1 转写：`artist:name`；带权：`0.8::artist:name::`。来源是用户画师集；不内置。
- `artist:` 前缀在 V4.5 Full 时有社区/旧说明；V5 是否识别、权重响应都**待实测**。
- 不要用 `@name`、`[[[artist:...]]]`、`<artists>` 当语法；`@` 是 NAI5 的 Prompt Chunk 引用。
- 旧 Noob2/其他模型权重不能保证平移；原集权重保留但需 A/B；可降 0.7–0.9 或换同组画师。
- 画师可能影响全图（不只脸）；多画师会融合，不是每人一个角色。

## 5. 权重（官方/社区）

- 官方：`1.5::tag::` 强调、`0.5::tag::` 弱化、`-1::tag::` 负权重（V4.5+）；`{}`/`[]` 也可。
- 社区有 `1.5:tag` 的单一来源说法，疑为转述错误；本版不用；只用 `::`。
- 2026-08-22 前后官方修过 0–1 权重 bug；修复前结论不再适用；权重别过高（社区：过高会崩/反向）。
- v1 只保留画师原集权重；正文其他强调权重先不加；先用减词/换 tag 解决。

## 6. 文字（简要）

- 官方：`text, english text` + 引号原文；或 `Text:` 放主串最末尾；V5 前端可把引号自动转 `Text:`；手写 `Text:` 会关闭自动。
- 最大 750 字符（Full）；v1 只支持一个短词/短语、大平面；Quality OFF；不要多行字段。
- 不要 UC 里加 `logo` / `text` / `numbers` 等冲突词；Light 预设不含 `logo`。
- 详细/失败处理见 `failure-modes.md`；复杂排版留 v2。

## 7. UC（官方预设）

- **Light（v1 默认；V5 Full）**：`lowres, bad hands, bad anatomy, artistic error, sepia, white haze, worst quality, very displeasing, jpeg artifacts, 0::ai-generated::`。
- Heavy：不含 bad hands/bad anatomy；含 `logo`、`negative space`、`blank page`、`multiple views` 等；有字/留白/多视图时换 Light。
- Human Focus = Heavy + `@_@, mismatched pupils, glowing eyes, bad anatomy`。
- v1 默认只选 Light 预设，不手写 UC。定向排查（全身脚崩）可加 1–2 个：`extra legs, extra feet, missing feet, fused legs, bad feet, floating feet, cropped feet`；不要长串。

## 8. 其他工具（v1 不使用）

- V5 Precise Reference（2026-11-24 上线）：Character/Style/Character&Style/Outfit；Strength 0–5；5 Anlas/参考图；多参考会融合；不能与 V5 inpaint 同用。→ v2 预留。
- V5 Full 有 Inpaint（含 Effort Medium/High）；V5 Precise Reference 不能用于 V5 inpaint。→ v3 预留。
- Vibe Transfer：截至 2026-12-21 未见 V5 上线公告；不作依赖。
- Enhance/Upscale：按界面/额度；v1 不依赖。

## 9. 待实测

- `artist:` 前缀和原集权重在 V5 的实际效果；
- 单角色在 832×1216 下全身/交互的稳定性；
- Quality Tags ON 对角色/画风的影响；
- 23/5.6/Euler Ancestral vs 28/Euler 的差异；
- 官方容量页的 750 tokens vs 750 characters 口径（按字符保守）。

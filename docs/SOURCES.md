# SOURCES

> 资料日期：2026-12-21（Asia/Tokyo）；后续能力可能变化。只引用链接与事实，不打包原文。

## 官方（NovelAI）

- [NovelAI Diffusion V5 发布](https://blognew.novelai.net/image-generation-novelai-diffusion-v5-is-here-c2df7c6b8d2d/)
- [Image Generation Models](https://docs.novelai.net/en/image/models/) — V5 Full/Curated；base prompt 上限；22 人；文字渲染上限。
- [Text Rendering](https://docs.novelai.net/en/image/textrendering/) — `text, english text`；`Text:` 末置；引号；EN/JA/ZH；字符上限。
- [Add Quality Tags Toggle](https://docs.novelai.net/en/image/qualitytags/) — V5 Full 标准档 `very aesthetic, masterpiece, no text`；轻量档 `very aesthetic, amazing quality, no text`。
- [Strengthening & Weakening](https://docs.novelai.net/en/image/strengthening-weakening/) — `{}`/`[]`、`1.5::…::`、负权重。
- [Undesired Content](https://docs.novelai.net/en/image/undesiredcontent/) — Light/Heavy/Human Focus/Furry Focus。
- [Tagging](https://docs.novelai.net/en/image/tags/) — 质量/美学/复杂度/年代/V5 专有 tag。
- [Multi-Character Prompting](https://docs.novelai.net/en/image/multiplecharacters/) — Character Prompts；V5 22 人、自由位置；本仓库 v1 仅单角色。
- [Precise Reference](https://docs.novelai.net/en/image/precisereference/) — V5 能力/限制（v2 预留）。
- [Steps & Prompt Guidance](https://docs.novelai.net/en/image/stepsguidance/) — Guidance 5–6；28 步内 Opus 免费。
- [V5 页面](https://novelai.net/v5)

## 社区（经验；非官方）

- [5ch Wiki：アーティスト](https://seesaawiki.jp/nai_ch/d/%A5%A2%A1%BC%A5%C6%A5%A3%A5%B9%A5%C8) — `artist:[name]`；V5 各 tag 效果差异。
- [NGA 讨论 tid=47415112](https://ngabbs.com/read.php?tid=47415112) — V5 画师串/负面变化（索引摘要；游客直连受限）。
- [MooshieUI Wiki: NovelAI Prompting](https://github.com/Mooshieblob1/MooshieUI/wiki/NovelAI-Prompting) — 工具侧说明（2026-12）。
- [dsh-novelai prompt-guide](https://github.com/ysiguu/dsh-novelai/blob/main/docs/prompt-guide.md) — B 站教程笔记（社区经验；如 28/5.6/Euler，非官方默认）。
- [5ch Wiki トップ](https://seesaawiki.jp/nai_ch/) — 日文社区入口。

## 本仓库的独立部分

- `SKILL.md`、`references/`、`tools/`、`examples/`：独立撰写/编写。
- 示例画师为虚构占位；无真实画师数据。

## 备注

- 画师 `artist:` 前缀、权重在 V5 的实际响应，以及 23/5.6/Euler Ancestral 等设置，仍需实测；见 `references/nai5-tag-syntax.md`。
- v2/v3 图像参考/编辑仅为接口预留，v1 未实现；见 `references/roadmap-v2-v3-interfaces.md`。

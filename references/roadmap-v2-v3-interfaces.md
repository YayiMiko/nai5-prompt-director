# 预留接口：v2 图像参考 / v3 图像编辑

> v1.0 **只实现 `mode: "tags"`**。以下为输入/输出字段预留，v1 明确拒绝非 tags 模式，不假装支持。  
> 未来能力以 NovelAI 当前实际支持为准；见 `nai5-tag-syntax.md` §8。

## 1. 统一输入清单（预留）

```json
{
  "mode": "tags",
  "brief": "……",
  "artist_set": "任意格式/路径/文本",
  "references": [],
  "edit": null,
  "output": "tag"
}
```

- `mode`: `tags`（v1）→ `reference`（v2）→ `edit`（v3）
- `artist_set`: 任意用户集；v1 已实现解析（docx/xlsx/txt/md/csv/json）。
- `references[]`: v2 用；每项：
  ```json
  {"role":"character|style|outfit","path":"...","strength":3,"fidelity":0.5,"use":"character"}
  ```
  - 预留 `strength`（0–5，V5 Precise Reference 档位）、`use`（character/style/character&style/outfit）、`preserve[]`。
- `edit`: v3 用：
  ```json
  {"source":"path","preserve":["face","hair","outfit","background"],"change":["pose","light"],"mask":"optional"}
  ```
- v1 读到 `mode != "tags"` 或非空 `references`/`edit` → 返回：“v1 只支持 tag；这些输入已保留，请等 v2/v3”。

## 2. 输出（预留）

v1 输出：

```json
{"mode":"tags","base_prompt":"...","character_1":"...","uc":null}
```

v2 追加：

```json
{"reference_plan":[{"role":"character","target":"...","strength":3,"note":"..."}]}
```

v3 追加：

```json
{"edit_plan":{"source":"...","preserve":["..."],"change":["..."],"note":"..."}}
```

## 3. 实现边界

- v2：角色/画风/服装参考；多参考可能融合（V5 已知）；不承诺分角色；不能与 V5 inpaint 同用。
- v3：原图保留/修改/局部；V5 Inpaint 支持范围、Effort、与 Precise Reference 的互斥需按当时界面核实。
- v1 不下载/不上传图像、不调用 NAI5 API、不写网页。
- 工具预留：`tools/artist_set.py` 已与 mode 无关；未来可加 `tools/reference_plan.py`、`tools/edit_plan.py`；不改 v1 的 tag 输出格式。

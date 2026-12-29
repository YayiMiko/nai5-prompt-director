# NAI5 Prompt Director

给 NovelAI Diffusion V5 Full 写单角色插画的文字提示词。它是一套交给 AI 阅读的 Skill：你描述角色和画面，AI 输出可粘贴到 NAI 的提示词。只写文字，不生成图片。

## 下载与版本

- **稳定版：v1.0** — [下载 zip](https://github.com/YayiMiko/nai5-prompt-director/releases/download/v1.0/nai5-prompt-director-v1.0.zip) · [Release 说明](https://github.com/YayiMiko/nai5-prompt-director/releases/tag/v1.0)
- `main` 分支：当前稳定版内容。

仓库里的 [main 构建快照](dist/nai5-prompt-director-main.zip) 跟随 `main` 生成，不替代 Release。

## 30 秒开始

1. 下载并解压稳定版 zip。
2. 把解压后的整个 `nai5-prompt-director/` 文件夹交给能读取文件的 AI；只给单个 `SKILL.md` 会缺少参考文档。
3. 先让它读说明：

   > 请读我提供的 `SKILL.md`，按里面的规则帮我写提示词。

   然后直接描述想画什么，完整例子见[提需求](#提需求)。

## 输出怎么用

每套成稿分为两部分，通常显示为两个带复制按钮的灰底框（Markdown 代码块）：

- **Base Prompt**：画面内容，包括动作、视线、环境、光线等；粘贴到 NAI 的主提示词输入框。
- **Character 1**：角色身份、外观、服装和材质；粘贴到 NAI 的 `Character 1` 输入栏。

只粘贴框内的英文标签，不要连标题一起粘。在 NAI 中打开 `Character 1`；默认写一张，要几套就在需求里说。下面只是格式示意（画师名是虚构占位，不要照抄；完整示例见[示例输出](examples/sample-output.md)）：

**Base Prompt**

```text
anime illustration, 0.8::artist:Sample Artist A::, 1.2::artist:Sample Artist C::, 0.6::artist:Sample Artist K::,
1girl, solo, upper body, sitting, looking down, sleepy, half-closed eyes, holding brass bookmark, open book, archive, rain on window, warm desk lamp, cool shadows
```

**Character 1**

```text
girl, chestnut hair, side braid, hazel eyes, dried flower hairpin, dark green turtleneck, cream shirt collar, brown pinafore dress, brass buttons
```

## 提需求

AI 读过 `SKILL.md` 后，直接说需求即可：

> 请按 SKILL.md，给一位刚下夜班的灯塔看守人设计三套不同场景的插画提示词。保持人物和衣服一致，不要第二个人，不写画师。

更多可直接复制的完整示例（原创角色、已有角色、改稿）见[提需求示例](examples/request-examples.md)。

## 默认设置与提醒

推荐起点：**V5 Full · 832×1216 · Steps 23 · Guidance 5.6 · Euler Ancestral · UC Light**；无字用 Quality Tags ON，有字用 OFF；对照时固定 seed。设置解释和更多限制见[使用说明](docs/USER-GUIDE.md)。

- 只写提示词，不生成图片；没有实际出图验证，不保证精确还原，建议先试一张。
- 没有提供画师集合就不写画师；临时稿和成稿分开，不覆盖旧稿。

## 可选工具

只用 AI 写提示词不需要 Python，也不用运行命令。若要使用自己的画师名单或编号画风组、做格式校验、保存画风记录，或随机抽热门角色，见[使用说明：可选工具与常见问题](docs/USER-GUIDE.md)。

私人资料放在 `.nai5-local/`，不会被 Git 记录，也不会进入发布包。

## 开发与许可

测试和打包见[测试与打包](docs/TESTING.md)；在仓库根目录运行 `python -m unittest discover -s tests -v` 可跑测试。许可证：[MIT + NO CLAUDE License (MITNC-1.0)](LICENSE)（详见[许可说明](docs/NOTICE.md)与[资料来源](docs/SOURCES.md)）。

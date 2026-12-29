# 成稿契约

一张一对代码块；标题、介绍、表格使用中文角色名和作品名，模型标签及画师原名保留原写法。下面只演示分栏，不是起手模板。

## 候车 · 原创角色

Base Prompt:
```text
1boy, solo, full body, sitting on bench, looking down, holding ticket, train platform, overcast, muted colors
```

Character 1:
```text
boy, short black hair, round glasses, olive coat, brown trousers, leather shoes
```

## 分栏与语法

- Base：画师可放开头或末尾；人数和 `solo` 各一次，选 `1girl`、`1boy` 或 `1other`。景别、动作、视线、表情、手持物、环境、光色与具体画面风格按需写。`anime illustration` 可选；没有固定风格后缀。
- Character 1：对应 `girl`、`boy` 或 `other` 开头。已知角色用核实的 `name (series), series`，原创直接写外观；服装、材质、固定配饰只写一次。不放人数、动作和表情。
- `artist:name` 或 `0.8::artist:name::`；带权且名字以数字结尾时必须是 `0.8::artist:sample7, ::`，无权则 `artist:sample7`。不要 `@`、`[bbox]`、`[text]`、`N::`、质量词或年份。仅保留原集权重，不给普通词随意加权。
- 英文逗号分隔，换行也保留分隔符；不塞中文解释、完整叙事句、占位符或反向注释。需要画面短字时用 `text, english text, "SIDE A"` 并关 Quality Tags。`Undesired Content:` 只在要求或定向排查时另列，常规使用 Light。
- 多套时每套独立完整。无额外要求时说明只留选人依据、必要假设和待测项。先核对语义，再运行检查器。示例虚构画师只用于格式测试，不能作为用户未提供名单时的替代。

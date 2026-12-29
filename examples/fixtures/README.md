# Fixtures（同一组虚构画师，五种格式）

用于验证 `tools/artist_set.py` 的任意格式解析：

| 文件 | 覆盖 |
|---|---|
| `sample-artists.docx` | Word 表格（8 行）+ 段落列表（4 行，`name | weight | group`） |
| `sample-artists.xlsx` | 2 个 sheet；表头 `artist/weight/group` 与中文表头；第二 sheet 组列留空→按 sheet 名归组 |
| `sample-artists.csv` | 英文表头 CSV |
| `sample-artists.json` | `{artists:[{name,weight,group}]}` |
| `sample-artists.txt` | 纯名单、`name | weight`、`[@name::w]`、`0.8::artist:name::`、`artist:name`、逗号列表 |

全部为**虚构占位名**，不是真实画师；仅用于格式测试。  
对应需求与输出见 `../sample-brief.md`、`../sample-output.md`。

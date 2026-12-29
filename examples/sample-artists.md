# 示例画师集（虚构占位名，不是真实画师）

> 用来演示“任意画师集”的格式；实际使用时替换为用户自己的集合。  
> 真实画师集请另行准备；以下为虚构占位名。

| artist | weight | group |
|---|---|---|
| Sample Artist A | 0.8 | 厚涂 |
| Sample Artist B | 1.0 | 厚涂 |
| Sample Artist C | 1.2 | 厚涂 |
| Sample Artist D | 1.0 | 厚涂 |
| Sample Artist E | 0.9 | 渐变 |
| Sample Artist F | 1.0 | 渐变 |
| Sample Artist G | 0.7 | 渐变 |
| Sample Artist H | 1.0 | 风格化 |
| Sample Artist I | 1.1 | 风格化 |
| Sample Artist J | 1.0 | 风格化 |
| Sample Artist K | 0.6 | 笔触 |
| Sample Artist L | 1.0 | 笔触 |

## 也兼容的写法（示例）

```text
Sample Artist M, Sample Artist N
[@Sample Artist O::0.8], [@Sample Artist P::0.9]
artist:Sample Artist Q, 0.75::artist:Sample Artist R::
```

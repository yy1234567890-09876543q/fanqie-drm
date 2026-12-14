# 番茄原生逐字歌词（Frida Java 桥）

之前走内存扫字符串，抓到的是**只读区里的缓存**，里面混着好几首歌，判不清是哪首的。
正解是直接用 Frida 的 Java 桥读 App 的歌词对象——数据结构清清楚楚。

---

## 类结构

```
com.dragon.read.music.util.lrc

LyricInfo
 ├ lineList : List<LyricLineInfo>
 └ musicId  : long                    ← 和播放条目一一对应

LyricLineInfo
 ├ time            : long             ← 行起始毫秒
 ├ text / originText : String
 ├ isLyricHeader   : boolean
 └ charInfoList    : List<kotlin.Triple>   ← (字起始ms, 字时长ms, 字)

LrcDownloadInfo（另一种形态）
 ├ lrcType
 ├ extraLyricHeaders
 ├ lrcContent      : String           ← 标准 LRC 文本
 └ translationLrcContent
```

## 为什么不能直接用 `.field.value`

Frida 的 Kotlin 对象访问有几个坑，踩完的结论是**必须反射**：

| 做法 | 结果 |
|---|---|
| `obj.time.value` | 取不到值（返回 undefined） |
| `list.size()` | `not a function` |
| `Java.cast(list, java.util.List).size()` | ✅ |
| `Java.cast(c, Triple).getFirst()` | ✅（逐字元素是 kotlin.Triple，不是 `LyricLineInfo$a`） |
| `f.get(obj)` | 用**原始对象**；字段表从 `Java.cast(obj, Cls).getClass()` 拿 |

## 步骤

```bash
# 1) 列出内存里所有 LyricInfo（musicId / 行数 / 首句）
python frida/run_session.py attach --js frida/lyric_java_list.js --out ./dumps --seconds 20

# 2) 按 musicId 导出其中一份（含逐字）
python frida/run_session.py attach --js frida/lyric_java_dump.js --out ./dumps --seconds 20
#   脚本里用 rpc.exports.setId(musicId) / rpc.exports.dump()

# 3) 日志 → 增强型 LRC
python lyric_java_to_lrc.py lyric.log -o 歌名.lrc
```

`lyric_java_dump.js` 的输出格式（send 传回，别用 console.log —— 它不稳）：

```
L|行号|时间ms|是否头部|文本
C|行号|字起始ms|字时长ms|字
```

## 输出示例（年轮 / 泡泡与茶）

```
L|2|13853|1|圆圈勾勒成指纹印在我的嘴唇
C|2|13323|377|圆
C|2|13700|423|圈
...
```

转成 LRC：

```
[noscale:1]
[00:13.323]<00:13.323>圆<00:13.700>圈<00:14.123>勾<00:14.340>勒<00:14.883>成...
```

## 踩过的坑

1. **isLyricHeader 对普通歌词行也是 true** —— 不能拿它过滤，按文本匹配「作词/作曲/编曲/母带…」。
2. **内存里同时有很多首的 LyricInfo**（缓存），必须按 musicId 挑，不能取「行数最多」那个。
3. **单曲循环很重要**：抓取/导出要几秒到几十秒，普通顺序播会跳到下一首，
   这时内存里已经是下一首的数据了。做之前先切**单曲循环**。
4. `console.log` 在多次 attach 后常常传不回宿主机 → 用 `send({line: "..."})`。
5. 歌词对象和音源要**同一个 item_id**：歌词的 `musicId` = 播放地址缓存里的 `item_id`，
   两边对上才是同一首歌（仅靠时长相等会配错）。

## 相关文件

| 文件 | 作用 |
|---|---|
| `frida/lyric_java_list.js` | 列出所有 LyricInfo：musicId / 行数 / 首句 |
| `frida/lyric_java_dump.js` | 按 musicId 导出全部行 + 逐字 |
| `lyric_java_to_lrc.py` | L/C 日志 → 增强型 LRC |

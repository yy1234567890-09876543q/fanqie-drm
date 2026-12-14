# 番茄畅听 音频 DRM 解密（TT DRM / CENC-AES-CTR）

把「番茄畅听」里播放的歌曲导出成 **可播放的 m4a / flac**，并自动配好 **LRC 歌词**。

不是录音，是真解密：CDN 上的音频是标准 **ISO CENC**（`cenc-aes-ctr`）加密的 MP4，
拿到 `spade_a` 就能派生出 `decryption_key`，逐样本 AES-CTR 解出明文音频。

---

## 实测结果

| 歌曲 | 输出 | 规格 | 验证 |
|---|---|---|---|
| 富士山下（陈奕迅） | `富士山下.m4a` | AAC 257 kbps / 246.8 s / 7.57 MB | ffmpeg 全量解码 **0 报错** |
| 季候风（深情版） | `季候风（深情版）.flac` | FLAC **24bit / 44.1 kHz / 1.64 Mbps** / 273.5 s / 53.6 MB | ffmpeg 全量解码 **0 报错** |
| 一路生花 | `一路生花.m4a` | AAC **260 kbps** / 256.26 s / 7.95 MB | 从内存取密钥，全量解码 **0 报错** |
| 诀爱（苍兰诀主题曲） | `诀爱.m4a` | AAC **260 kbps** / 189.31 s / 5.87 MB | 从内存取密钥，全量解码 **0 报错** |

其中 24bit 无损档是从响应的第 4 个音质档解出来的，比 App 默认播放的“标准音质”高很多。

> **两条路都能走**：中间人抓包（路线 A）适合还没上证书锁定的版本；
> 一旦 `api3.novelfm.com` 走原生 TTNet 锁定，就用**扫内存**（路线 B）——
> 它同时能把 App 自己的**逐字歌词**一起捞出来。


---

## 原理（三段）

```
1. 抓            透明 TLS 中间人 → play 接口响应（chunked + gzip）
                 → 拿到 spade_a + main_url + encryption_method

2. 派生密钥      spade_a --(derive)--> decryption_key (hex)
                 算法见 docs/algorithm.md

3. 解密          下载 main_url → 解析 stsz/stco/stsc/senc
                 → 逐样本 AES-CTR → 明文 AAC/FLAC → ffmpeg 转封装
```

抓包环境（Android + root + iptables 透明劫持）见 [docs/setup-android.md](docs/setup-android.md)，
算法细节（含派生伪代码、踩坑记录）见 [docs/algorithm.md](docs/algorithm.md)。

---

## 路线 B：扫内存（证书锁定之后用这条）

番茄的播放接口在原生层做了证书锁定，中间人抓不到响应。但播放信息解析后
会留在进程内存里，Frida 扫一遍就能整段捞出来——**顺带能把 App 自己的逐字歌词一起拿到**。

```bash
# 1) 设备上跑 frida-server
adb root && adb push frida-server /data/local/tmp/
adb shell "su -c 'chmod 755 /data/local/tmp/frida-server'"
adb shell "su -c 'nohup /data/local/tmp/frida-server -D >/dev/null 2>&1 &'"
adb forward tcp:27042 tcp:27042

# 2) 冷启动 App 并挂上 dump 脚本（会重启 App）
python frida/run_session.py spawn --js frida/dump_playinfo.js --out ./dumps --seconds 240

# 3) 在 App 里播放目标歌曲，命中后自动落盘
#    dumps/dump_playinfo_spade_1.bin ...

# 4) 下载 + 推导密钥 + 解密（自动验证解码）
python from_dump.py dumps/dump_playinfo_spade_1.bin -o "一路生花" --song-dir ./songs
python tools/verify_audio.py "./songs/一路生花.m4a"
```

```
配对数 4
  [0] 5:highest  下载 8335039 字节
✓ 用第 0 组保存：songs/一路生花.m4a
   aac / 44100 Hz / 2 声道 / 256.26 秒 / 8335039 字节
```

### 歌词：同一份内存里的 `lyric_text`

```bash
python frida/run_session.py spawn --js frida/scan_lyric.js --out ./dumps --seconds 240
python extract_lyric.py "dumps/scan_lyric_*.bin" -o ./songs/一路生花.lrc --expect 海上的晚霞
```

```
取自 scan_lyric_plain_14.bin
  37 行 / 235.2 秒 / 逐字 469 个
  首句: 海上的晚霞像年少的浪花
已写入 ./songs/一路生花.lrc
```

细节见 [docs/memory-hook.md](docs/memory-hook.md) 和 [docs/lyric-format.md](docs/lyric-format.md)。

---

## 用法（路线 A：中间人抓包）

### 0. 依赖

```bash
pip install cryptography
# 还需要 ffmpeg / ffprobe 在 PATH 里（或用 FFMPEG / FFPROBE 环境变量指定）
```

### 1. 抓响应

```bash
python mitm_proxy.py gen-ca      # 只做一次，生成 ca.crt / ca.key
python mitm_proxy.py run         # 监听 0.0.0.0:8903，响应体落到 bodies/
```

按 [docs/setup-android.md](docs/setup-android.md) 把 CA 装进设备、配好 iptables，
然后在 App 里播一首歌。抓到时会打印：

```
[HIT] api5-sinfonlineb.novelfm.com  POST /novelfm/playerapi/...  -> 0003_....bin
```

### 2. 看有哪些候选

```bash
python tools/scan_bodies.py
```

```
0003_api5-sinfonlineb_novelfm_com.bin #0  dur=232.969  spade=kLwe9Fm/IvJyvD3sd...  https://v5-gzb-se-...
0003_api5-sinfonlineb_novelfm_com.bin #1  dur=?        spade=lrwY+l+AI/lvsCLLXIM...
```

### 3. 导出（自动挑最高音质 + 自动配歌词）

```bash
python export.py bodies/0003_api5-sinfonlineb_novelfm_com.bin 富士山下 陈奕迅
```

```
  档位 #0  key=8ced477a665e4fc692fb93c9d2dfb466  2103282 字节
  档位 #1  key=f9f0f7c0579a42138bba387755983c7e  8027738 字节
  档位 #2  key=a0de8da5da8b4c5aa37248d18b5bcad3  4078113 字节
音频: songs/富士山下.m4a  codec=aac  7.57 MB
歌词: songs/富士山下.lrc  (匹配 富士山下 - 陈奕迅, 65 行)
```

---

## 文件说明

| 文件 | 作用 |
|---|---|
| `mitm_proxy.py` | 透明 TLS 中间人；支持 CONNECT 与 iptables 重定向、自动 dechunk+gunzip 落盘 |
| `ttdrm.py` | `spade_a → decryption_key` 派生，可单独当库用 |
| `cenc.py` | CENC 逐样本 AES-CTR 解密 |
| `export.py` | 一键：解密所有档位 → 挑最大 → 转封装 → 配歌词 |
| `from_dump.py` | **内存路线**：dump → 反转义 → 配对 → 下载 → 推导密钥 → 解密 → 校验 |
| `fanqie_lyric.py` | 番茄逐字歌词格式解析 → 增强型 LRC（`<mm:ss.xxx>字`） |
| `extract_lyric.py` | 从内存块里挑出属于这首歌的歌词，写成 LRC（带 `[noscale:1]`） |
| `frida/unpin.js` | Java + 原生双路去证书锁定（部分接口有效） |
| `frida/dump_playinfo.js` | 扫内存找 `spade_a`，整段 dump 含加密信息的 8 KB |
| `frida/scan_lyric.js` | 扫内存找 `lyric_text`（明文/转义/UTF-16 三形态） |
| `frida/run_session.py` | 起/挂 App 并加载 hook 脚本，把内存块落盘 |
| `tools/scan_bodies.py` | 扫描抓到的响应，列出 spade/url/时长 |
| `tools/verify_audio.py` | 全量解码校验（密钥配错会立刻暴露） |
| `docs/setup-android.md` | 抓包环境搭建（root、系统证书、iptables） |
| `docs/algorithm.md` | 派生伪代码、CENC 结构、踩坑记录 |
| `docs/memory-hook.md` | 扫内存取播放信息：原理、脚本、踩过的坑 |
| `docs/lyric-format.md` | 歌词格式、时间轴陷阱（为什么不该拉伸）、版本匹配 |
| `docs/lyric-java.md` | **Java 桥读原生逐字歌词**：LyricInfo 结构、反射踩坑、musicId 配对 |
| `frida/lyric_java_list.js` | 列出内存里所有 LyricInfo（musicId / 行数 / 首句） |
| `frida/lyric_java_dump.js` | 按 musicId 导出全部行 + 逐字时间戳 |
| `lyric_java_to_lrc.py` | L/C 日志 → 增强型 LRC（逐字） |
| `play_cache_grab.py` | 从「播放地址磁盘缓存」按 item_id 取 spade/url（最硬的配对依据） |

---

## 适用面

这套东西针对的是**字节系播放器**（`libttmplayer.so` + `libttffmpeg.so` + `libkryptonaudio.so`），
也就是说同样思路适用于红果短剧、西瓜视频等同一套 TT DRM 的产品 —— 只要它们的
播放接口也回 `encrypt_info.spade_a` 且 `encryption_method` 是 `cenc-aes-ctr`。

不是这一类 DRM 的产品（Widevine、自研流密码等）用不了。

---

## 免责声明

仅供安全研究与个人学习使用：验证对自有设备、自有账号、本人有权访问的内容。请勿用于传播受版权保护的内容。

MIT License，见 [LICENSE](LICENSE)。

---

## 路线 C：Java 桥 + 播放缓存（最准，推荐）

前面两条路都会「猜」：扫内存扫到的是多首歌的缓存，得靠时长/文本去配。
现在有两条**带 id 的**路，能严格配对：

```
歌词：Frida Java 桥读 LyricInfo       → musicId = 7644169073273621528
音源：App 的播放地址磁盘缓存            → item_id = 7644169073273621528   （同一个值）
```

### 步骤

```bash
# ① 先在番茄里切「单曲循环」（否则几十秒后自动跳歌）
#    播放页左下角 → 单曲

# ② 读歌词对象
python frida/run_session.py attach --js frida/lyric_java_list.js --out ./dumps --seconds 15
#    → 列出一堆 LyricInfo，找到「圆圈勾勒成指纹…」那条的 musicId

# ③ 按 musicId 导出逐字歌词
#    （lyric_java_dump.js 里调 exports.setId(musicId) 再 exports.dump()）

# ④ 转 LRC
python lyric_java_to_lrc.py lyric.log -o songs/年轮/年轮.lrc

# ⑤ 从磁盘缓存拿同一 item_id 的 spade + main_url，下载解密
adb shell "su -c 'cat /data/data/com.xs.fm/files/play_address_disk_cache/prefix_public_music/* > /sdcard/pc.bin'"
adb pull /sdcard/pc.bin ./pc.bin
python from_dump.py ./pc.bin -o 年轮 --song-dir ./songs

# ⑥ 重封装（去掉 sinf，Windows 播放器才认）
ffmpeg -i 年轮.m4a -c copy -movflags +faststart 年轮.ok.m4a
```

细节见 [docs/lyric-java.md](docs/lyric-java.md)。

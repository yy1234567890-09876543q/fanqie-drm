# 内存里取播放信息（绕过证书锁定）

番茄畅听的播放接口 `api3.novelfm.com` 在 **原生层** 做了证书锁定（TTNet / BoringSSL），
Java 层的 `TrustManager` hook 罩不住，中间人抓不到 `spade_a` 和 `main_url`。

但有一条稳得多的路：**不动网络，直接读进程内存**。播放信息会被解析成 JSON 留在内存里，
Frida 扫一遍就能整段捞出来。

---

## 为什么这招好用

| 方式 | 需要 | 稳定性 |
|---|---|---|
| 中间人抓包 | 装 CA + iptables 重定向 + 去证书锁定 | 原生锁定后基本失效 |
| Java 层 unpin | 只有 Java 的 OkHttp 生效 | 大部分接口走 native，无效 |
| **扫内存** | 只要 frida-server | **和 TLS 无关，稳** |

内存里的 JSON 长这样（转义过的）：

```json
{"video_list":[{"main_url":"https://.../tos/cn/...",
                "backup_url":"https://...",
                "video_meta":{"quality":"highest","vtype":"m4a",...}},
               {"main_url":"...","encrypt_info":{"encrypt":true,
                "kid":"6a24d6ab...","spade_a":"rLwi9GW/...==",
                "encryption_method":"cenc-aes-ctr"},
                "gear_des_key":"0:M4A|1:audio_encrypt|2:aac|5:highest|10000:105"}]}
```

---

## 步骤

### 1. 设备准备

```bash
adb root
adb push frida-server /data/local/tmp/
adb shell "su -c 'chmod 755 /data/local/tmp/frida-server'"
adb shell "su -c 'nohup /data/local/tmp/frida-server -D >/dev/null 2>&1 &'"
adb forward tcp:27042 tcp:27042
```

### 2. 起会话 + 落盘

```bash
python frida/run_session.py spawn --js frida/dump_playinfo.js --out ./dumps --seconds 240
```

`dump_playinfo.js` 做的三件事：

1. 扫内存里所有 `spade_a`（`73 70 61 64 65 5f 61`）出现的位置
2. 只保留后面 400 字节内出现 `encryption_method` 的（那才是真正的加密信息块，不是代码里的字符串常量）
3. 从命中点往前 2200 字节、向后 5800 字节整段落盘（8 KB）

### 3. 在 App 里播放目标歌曲

播放时播放信息才进内存。扫 6 秒一轮，命中了会自动落盘 `dumps/dump_playinfo_spade_N.bin`。

### 4. 下载 + 解密

```bash
python from_dump.py dumps/dump_playinfo_spade_1.bin -o "一路生花" --song-dir ./songs
python tools/verify_audio.py "./songs/一路生花.m4a"
```

`from_dump.py` 会：

- 反转义（`\"` → `"`，`\u0026` → `&`）
- **按 `main_url` 切块**再在块内找 `spade_a`（两者隔着 `encrypt_info` 等字段，正则跨不过去）
- 优先挑 `gear_des_key` 里含 `highest` / `higher` 的音轨
- `spade_a` → `ttdrm.try_derive` → 16 字节 hex key
- CENC 解密后**先用 ffmpeg 试解码 20 秒**，0 报错才落盘

---

## 踩过的坑

**配对错位**：一开始用 `"main_url":"..."` 后 200 字节内找 `spade_a` 的正则，
结果跨到了下一组，密钥张冠李戴，解出来一堆
`Number of bands exceeds limit` / `Reserved bit set`。
改成分块配对后一次通过。

**扫到配置对象**：内存里也有 `"lyric_text_cache": false` 这种配置键，
扫 `lyric_text` 会先命中它。所以歌词扫描要认三种形态，且要挑内容。

**frida 进程枚举失败**：某些环境下 `enumerate_processes()` 报
`unable to find process with name 'system_server'`，但 `spawn()` 仍然可用 ——
所以优先用 spawn 模式。

---

## 更稳的一条：播放地址磁盘缓存

App 会把每次的播放信息**写到磁盘**：

```
/data/data/com.xs.fm/files/play_address_disk_cache/prefix_public_music/<hash>
```

一个文件里同时有 `item_id`、`duration`、`spade_a`、`main_url`、`gear_des_key`：

```
item_id   = 7644169073273621528
duration  = 228.68
spade_a   = nLwSx1mJEs5vgRPRaKsk+229FcFFiTnAa4wgwmqSEN9CpgqdnQ==
main_url  = https://v3-novelfm.novelfmvod.com/...
gear      = 5:higher
```

**它和歌词对象的 `musicId` 是同一个值** —— 这是目前最硬的配对依据。

```bash
# 取缓存（需要 root）
adb -s 127.0.0.1:5555 shell "su -c 'cat /data/data/com.xs.fm/files/play_address_disk_cache/prefix_public_music/* > /sdcard/pc.bin'"
adb -s 127.0.0.1:5555 pull /sdcard/pc.bin ./pc.bin

# 直接喂给 from_dump.py（它会反转义、配对、下载、解密）
python from_dump.py ./pc.bin -o 年轮 --song-dir ./songs
```

`play_cache_grab.py` 把上面两步包了一下。

### 单曲循环 / OCR 以外的两个坑

**① 一定要先开单曲循环**

抓取那几十秒里歌放完了会自动跳下一首，内存里就变成下一首的数据了。
在番茄播放页左下角切「单曲」再操作。

**② 别用时长相等人**

之前拿 `spade` 块按「时长≈目标」挑，结果挑中另一首（时长碰巧接近）。
现在改成按 `item_id` 对：`musicId`（歌词） = `item_id`（播放缓存）。

**③ 解密后的 m4a 要重封装一遍**

CENC 解密只改了样本数据，`stsd` 里的 `sinf/schm/tenc` 保护声明还在，
Windows 媒体播放器看到 `sinf` 就报 `0xC00D36C4`。重封装即可去掉：

```bash
ffmpeg -i 年轮.m4a -c copy -movflags +faststart 年轮.fixed.m4a
# 之后 sinf/schm/tenc/senc 全部消失
```

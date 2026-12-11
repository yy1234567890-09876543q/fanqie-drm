# 算法细节

## 响应长什么样

play 接口（`api5-sinfonlineb.novelfm.com`）返回的 JSON 里，关键是这样一段：

```json
{
  "video_list": [
    {
      "main_url": "https://v5-gzb-xxxx.novelfmvod.com/....../?a=3040&...&mime_type=audio_mp4",
      "bit_rate": 132207,
      "audio_sample_rate": "44100"
    }
  ],
  "encrypt_info": {
    "encrypt": true,
    "kid": "6a9be0d7f8818b6527cfdf3b0081690a",
    "spade_a": "kLwe9Fm/IvJyvD3sdJU47nSVDMV2vD7yQL45wnOIDMNevxaYmA==",
    "encryption_method": "cenc-aes-ctr"
  }
}
```

一次响应里通常有 **3~4 组**（对应 标准/高/无损/省流 各档），
每组 `video_list[i]` 配 `encrypt_info[i]`，**必须成套使用**，配错就是解不开。

## 密钥派生

```
b = base64decode(spade_a)                      # 37 字节左右
v = b[0] ^ b[1] ^ b[2]
head_len = v - ord('0')
tail_len = len(b) - v + 47

k    = b[n-head_len-2] ^ b[n-head_len-1]
head = bytes(last head_len bytes) ^ k          # "app_v2" / "web_v2" ⇒ V2 变体
tail = b[1 : 1+tail_len]

# V1:  out[i] = (b[i] ^ b[i-2]) + δ(i)
# V2:  先交换相邻字节对，再 out[i] = (b[i]^b[i-2]) - b[i-1] + δ(i)
# 哨兵: b[-2] = 0xFA, b[-1] = 0x55
# δ(i) = flag ? +(21+popcount(i)) : -(21+popcount(i))     flag 默认 0

out[0]         = verLen（一个十六进制字符）
out[1:-verLen] = decryption_key（hex 字符串，16 或 32 字节）
out[-verLen:]  = 版本标记
```

实例：

```
spade_a = "kLwe9Fm/IvJyvD3sdJU47nSVDMV2vD7yQL45wnOIDMNevxaYmA=="
out     = "15205d688891b4c3ea9bb06e5ad12f28f1"
          │└────────── 32 位 hex key ─────────┘│
          │ verLen                         版本标记
decryption_key = 5205d688891b4c3ea9bb06e5ad12f28f
```

如果版本标记是 `2` 且带了 authKey，则 `out1` 还要再过一层 AES-256-GCM：

```
key = ASCII(md5hex(authKey + str(authIdx)))     # 32 字符当 32 字节密钥
iv  = 4b68454b9cabee47ca04f404
tag = 密文最后 16 字节
明文 = 十六进制 decryption_key
```

番茄畅听这条链路 **没有设 authKey**，走的是 V1 直出。

## CENC 解密

文件结构（`test_audio.mp4`）：

```
moov/trak/mdia/minf/stbl
 ├─ stsz      样本大小表
 ├─ stco      每个 chunk 的文件偏移
 ├─ stsc      chunk 里有多少个样本
 ├─ senc      每样本 IV（8 字节）+ 可选 subsample
 ├─ saiz      每样本辅助信息大小（这里 = IV 长度）
 └─ saio      辅助信息偏移
mdat         实际的加密音频帧
```

流程：

1. `stsz` + `stco` + `stsc` → 算出每个样本在文件里的 `(offset, size)`
2. `senc` → 逐样本 IV，长度取 `saiz` 的 `default_sample_info_size`（这里是 8）
3. 每个样本独立 AES-CTR：计数器初值 = IV 补零到 16 字节
4. 就地替换 mdat 里的字节，其余盒子不动

音频没有 subsample，所以不用处理 `senc` 的 subsample 分支。

## 验证方法

```bash
ffmpeg -v error -i out.m4a -f null -        # 报错行数应为 0
ffmpeg -i out.m4a -af volumedetect -f null -  # mean_volume 应为 -10 dB 上下
```

解错密钥的典型症状：

```
Number of bands (42) exceeds limit (25)
channel element 2.5 is not allocated
Error submitting packet to decoder: Invalid data found
```

## 我们踩过的坑

1. **响应是 chunked + gzip**：直接 gunzip 会失败，必须先按 chunk 长度切分再解压
2. **spade 和 url 必须同一条**：拿 A 歌的 key 解 B 歌的文件，容器能读、帧全乱
3. **`setStringOption` 挂不上**：`com.ss.ttvideoengine.TTVideoEngine` 的这些方法都是 native，Frida 的 `implementation` 拿到的是 null —— 直接从响应体里取 `spade_a` 更省事
4. **系统证书重启失效**：tmpfs 覆盖是临时的，重启设备要重装 CA
5. **不要用系统代理**：App 无视它，必须 iptables 透明劫持 + 封 UDP/443

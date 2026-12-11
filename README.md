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

其中 24bit 无损档是从响应的第 4 个音质档解出来的，比 App 默认播放的“标准音质”高很多。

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

## 用法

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
| `tools/scan_bodies.py` | 扫描抓到的响应，列出 spade/url/时长 |
| `docs/setup-android.md` | 抓包环境搭建（root、系统证书、iptables） |
| `docs/algorithm.md` | 派生伪代码、CENC 结构、踩坑记录 |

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

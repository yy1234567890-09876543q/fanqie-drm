"""从内存 dump 里取出「音源 + 密钥」配对，下载并解密成可播放文件。

配合 frida/dump_playinfo.js 使用：那个脚本把含 spade_a 的内存块落盘，
这个脚本负责反转义、配对、下载、推导密钥、CENC 解密，并验证解码是否干净。

内存里的 JSON 是转义过的（\\" 和 \\u0026），且 main_url 与 spade_a 之间
隔着 encrypt_info 等字段，所以按「main_url 切块」再在块内找 spade_a。

用法：
    python from_dump.py spade_dump_t1_1.bin -o "歌名"
    python from_dump.py spade_dump_t1_1.bin -o out.m4a --song-dir ./songs
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cenc  # noqa: E402
import ttdrm  # noqa: E402

FFMPEG = os.environ.get("FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("FFPROBE", "ffprobe")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120 Safari/537.36"}


def pairs(text):
    """反转义后按 main_url 切块，取同一块里的 spade_a / gear_des_key。"""
    text = text.replace('\\"', '"').replace("\\u0026", "&").replace("\\/", "/")
    out = []
    for m in re.finditer(r'"main_url":"', text):
        pos = m.start()
        start = pos + len('"main_url":"')
        end = text.find('"', start)
        if end < 0:
            continue
        url = text[start:end]
        if not url.startswith("http"):
            continue
        chunk = text[pos:pos + 4000]
        sp = re.search(r'"spade_a":"([^"]{10,160})"', chunk)
        gear = re.search(r'"gear_des_key":"([^"]{0,120})"', chunk) \
            or re.search(r'"quality":"([^"]{0,20})"', chunk)
        if sp:
            out.append((url, sp.group(1), gear.group(1) if gear else ""))
    seen, uniq = set(), []
    for u, s, g in out:
        if (u, s) in seen:
            continue
        seen.add((u, s))
        uniq.append((u, s, g))
    return uniq


def derive_hex_key(spade_b64):
    """spade_a → 16 字节 hex 密钥。

    兼容两种 ttdrm 接口：
        derive_key(spade) -> (key_hex | None, 说明)
        try_derive(spade) -> [('hexkey', '...'), ...]
    """
    for flag in (0, 1):
        # 新接口
        fn = getattr(ttdrm, "derive_key", None)
        if fn:
            try:
                key, _ = fn(spade_b64, flag=flag)
            except Exception:
                key = None
            if key:
                return key.decode() if isinstance(key, bytes) else key
        # 旧接口
        fn2 = getattr(ttdrm, "try_derive", None)
        if fn2:
            try:
                res = fn2(spade_b64, flag=flag) or []
            except Exception:
                res = []
            for item in res:
                if isinstance(item, (tuple, list)) and len(item) == 2 and item[0] == "hexkey":
                    v = item[1].decode() if isinstance(item[1], bytes) else item[1]
                    if len(v) == 32:
                        return v
    return None


def decode_errors(path, seconds=20):
    """用 ffmpeg 试解码，返回错误行数（0 = 密钥和音源匹配）。"""
    try:
        r = subprocess.run([FFMPEG, "-v", "error", "-t", str(seconds), "-i", path,
                            "-f", "null", "-"], capture_output=True, text=True, timeout=300)
        return len((r.stderr or "").strip().splitlines())
    except Exception:
        return 999


def probe(path):
    try:
        r = subprocess.run([FFPROBE, "-v", "error", "-show_entries",
                            "format=duration,bit_rate", "-show_entries",
                            "stream=codec_name,sample_rate,channels",
                            "-of", "json", path], capture_output=True, text=True, timeout=120)
        return json.loads(r.stdout or "{}")
    except Exception:
        return {}


def main():
    ap = argparse.ArgumentParser(description="内存 dump → 下载 → 解密")
    ap.add_argument("dump", help="frida 落盘的内存块（*.bin）")
    ap.add_argument("-o", "--out", required=True,
                    help="输出名（不含扩展名则存为 <名字>.m4a）")
    ap.add_argument("--song-dir", default=".", help="输出目录，默认当前目录")
    ap.add_argument("--min-peak", type=float, default=0.0,
                    help="预留：只接受某个相关度以上的音轨")
    args = ap.parse_args()

    text = open(args.dump, "rb").read().decode("utf-8", "replace")
    ps = pairs(text)
    print("配对数 %d" % len(ps))
    if not ps:
        print("没找到 (main_url, spade_a) 配对 —— 确认 dump 里含 encrypt_info")
        return 1

    def _rank(gear):
        g = gear or ""
        if "lossless" in g:
            return 0
        if "highest" in g:
            return 1
        if "higher" in g:
            return 2
        return 3

    ps.sort(key=lambda t: _rank(t[2]))
    os.makedirs(args.song_dir, exist_ok=True)

    for i, (url, spade, gear) in enumerate(ps):
        key = derive_hex_key(spade)
        if not key:
            print("  [%d] 密钥推导失败，跳过" % i)
            continue
        tmpdir = tempfile.mkdtemp(prefix="fanqie_")
        enc = os.path.join(tmpdir, "dl.enc")
        tmp_out = os.path.join(tmpdir, "out.m4a")
        try:
            data = urllib.request.urlopen(urllib.request.Request(url, headers=UA),
                                          timeout=180).read()
            open(enc, "wb").write(data)
            print("  [%d] %s  下载 %d 字节" % (i, gear[:24] or "?", len(data)))
            cenc.decrypt(enc, tmp_out, key)
        except Exception as e:
            print("  [%d] 失败 %r" % (i, e))
            continue

        errs = decode_errors(tmp_out)
        if errs != 0:
            print("  [%d] 解码错误 %d 行（密钥与音源不匹配），换下一组" % (i, errs))
            continue

        name = args.out
        if not os.path.splitext(name)[1]:
            name += ".m4a"
        final = os.path.join(args.song_dir, name)
        try:
            os.replace(tmp_out, final)
        except OSError:
            import shutil
            shutil.move(tmp_out, final)
        for p in (enc,):
            try:
                os.remove(p)
            except Exception:
                pass
        info = probe(final)
        st = (info.get("streams") or [{}])[0]
        fmt = info.get("format") or {}
        codec = st.get("codec_name") or ""
        # 番茄的无损档是 FLAC 装在 MP4 里，VLC 播这种会崩 —— 重封装成真 .flac
        if codec == "flac":
            flac_out = os.path.splitext(final)[0] + ".flac"
            r = subprocess.run([FFMPEG, "-v", "error", "-y", "-i", final,
                                "-c", "copy", "-f", "flac", flac_out],
                               capture_output=True, text=True, timeout=900)
            if r.returncode == 0 and os.path.exists(flac_out):
                os.remove(final)
                final = flac_out
                info = probe(final)
                st = (info.get("streams") or [{}])[0]
                fmt = info.get("format") or {}
        print("✓ 用第 %d 组保存：%s" % (i, final))
        print("   %s / %.0f Hz / %s 声道 / %.2f 秒 / %s 字节" % (
            st.get("codec_name"), float(st.get("sample_rate") or 0),
            st.get("channels"), float(fmt.get("duration") or 0),
            os.path.getsize(final)))
        return 0

    print("没有一组能干净解码")
    return 2


if __name__ == "__main__":
    sys.exit(main())

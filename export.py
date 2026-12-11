"""一键导出：从抓到的 play 接口响应 -> 解密最高音质 -> 抓歌词。

用法:
    python export.py <捕获的响应.bin> <歌名> [歌手]

响应可以是 mitm_proxy.py 存下来的原始 body（chunked/gzip 都可以）。
"""

import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
import gzip

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from ttdrm import derive_key          # noqa: E402
from cenc import decrypt as cenc_decrypt  # noqa: E402

SONGS = os.path.join(HERE, "songs")
FF = os.environ.get("FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("FFPROBE", "ffprobe")
UA = {"User-Agent": "okhttp/4.2.243.16"}


def dechunk(data: bytes) -> bytes:
    out = b""
    i = 0
    while i < len(data):
        j = data.find(b"\r\n", i)
        if j < 0:
            break
        try:
            size = int(data[i:j].split(b";")[0].strip(), 16)
        except Exception:
            break
        if size == 0:
            break
        out += data[j + 2:j + 2 + size]
        i = j + 2 + size + 2
    return out if out else data


def load_response(path: str) -> str:
    raw = open(path, "rb").read()
    data = dechunk(raw)
    if data[:2] == b"\x1f\x8b":
        try:
            data = gzip.decompress(data)
        except Exception:
            pass
    return data.decode("utf-8", "replace").replace('\\"', '"').replace("\\u0026", "&")


def decrypt_best(text: str):
    spades = re.findall(r'"spade_a":"([^"]+)"', text)
    urls = re.findall(r'"main_url":"(https://[^"]+)"', text)
    if not spades or not urls:
        raise SystemExit("响应里没有 spade_a / main_url，确认抓的是 play 接口")

    best = None
    for i in range(min(len(spades), len(urls))):
        key, how = derive_key(spades[i])
        if not key:
            print("  档位 #%d 派生失败: %s" % (i, how))
            continue
        enc = os.path.join(SONGS, "_enc_%d.mp4" % i)
        if not os.path.exists(enc) or os.path.getsize(enc) < 300000:
            req = urllib.request.Request(urls[i], headers=UA)
            open(enc, "wb").write(urllib.request.urlopen(req, timeout=180).read())
        dec = os.path.join(SONGS, "_dec_%d.mp4" % i)
        cenc_decrypt(enc, dec, key)
        size = os.path.getsize(dec)
        print("  档位 #%d  key=%s  %d 字节" % (i, key, size))
        if best is None or size > best[2]:
            best = (i, dec, size)
    return best


def grab_lyric(name: str, artist: str):
    h = {"User-Agent": "Mozilla/5.0", "Referer": "https://music.163.com/"}
    q = urllib.parse.quote(("%s %s" % (name, artist)).strip())
    url = "https://music.163.com/api/search/get?s=%s&type=1&limit=10" % q
    try:
        r = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=25).read())
    except Exception as e:
        return None, "搜索失败 %r" % (e,)
    songs = r.get("result", {}).get("songs") or []
    if not songs:
        return None, "没搜到"

    base = re.split(r"[（(]", name)[0]
    bad = ("伴奏", "DJ", "广场舞", "remix", "Remix", "纯音乐", "翻自")
    cands = [s for s in songs if not any(b in s["name"] for b in bad)] or songs

    pick = None
    for s in cands:
        if artist and artist in "".join(a["name"] for a in s.get("artists", [])):
            pick = s
            break
    if pick is None:
        for s in cands:
            if s["name"].replace(" ", "") == base.replace(" ", ""):
                pick = s
                break
    pick = pick or cands[0]

    u2 = "https://music.163.com/api/song/lyric?id=%s&lv=-1&kv=-1&tv=-1" % pick["id"]
    r2 = json.loads(urllib.request.urlopen(urllib.request.Request(u2, headers=h), timeout=25).read())
    matched = "%s - %s" % (pick["name"], "".join(a["name"] for a in pick.get("artists", [])))
    return r2.get("lrc", {}).get("lyric"), matched


def main():
    if len(sys.argv) < 3:
        print("用法: python export.py <响应.bin> <歌名> [歌手]")
        raise SystemExit(1)
    body, name = sys.argv[1], sys.argv[2]
    artist = sys.argv[3] if len(sys.argv) > 3 else ""

    os.makedirs(SONGS, exist_ok=True)
    text = load_response(body)
    best = decrypt_best(text)
    if not best:
        raise SystemExit("全部档位解密失败")

    idx, dec, _ = best
    probe = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "stream=codec_name",
                            "-of", "csv=p=0", dec], capture_output=True, text=True)
    codec = (probe.stdout or "").strip().splitlines()[0] if probe.stdout.strip() else "aac"
    ext = ".flac" if codec == "flac" else ".m4a"
    out = os.path.join(SONGS, name + ext)
    subprocess.run([FF, "-y", "-v", "error", "-i", dec, "-c", "copy",
                    "-metadata", "title=%s" % name,
                    "-metadata", "artist=%s" % artist, out], check=False)
    print("音频: %s  codec=%s  %.2f MB" % (out, codec, os.path.getsize(out) / 1024.0 / 1024))

    lrc, matched = grab_lyric(name, artist)
    if lrc:
        lp = os.path.join(SONGS, name + ".lrc")
        open(lp, "w", encoding="utf-8").write(lrc)
        print("歌词: %s  (匹配 %s, %d 行)" % (lp, matched, len(lrc.splitlines())))
    else:
        print("歌词: 没找到 (%s)" % matched)

    for f in os.listdir(SONGS):
        if f.startswith("_enc_") or f.startswith("_dec_"):
            try:
                os.remove(os.path.join(SONGS, f))
            except Exception:
                pass


if __name__ == "__main__":
    main()

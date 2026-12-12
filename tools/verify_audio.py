"""校验导出的音频：能不能完整解码、参数是多少。

解密最容易翻车的点是「密钥和音源配错」，症状是
    Number of bands exceeds limit / Reserved bit set
所以导出后一定跑一遍全量解码。

用法：
    python verify_audio.py ./songs/一路生花.m4a
"""

import json
import os
import subprocess
import sys

FFMPEG = os.environ.get("FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("FFPROBE", "ffprobe")


def probe(path):
    r = subprocess.run([FFPROBE, "-v", "error", "-show_entries",
                        "format=duration,bit_rate,format_name", "-show_entries",
                        "stream=codec_name,sample_rate,channels",
                        "-of", "json", path], capture_output=True, text=True, timeout=120)
    return json.loads(r.stdout or "{}")


def full_decode(path):
    r = subprocess.run([FFMPEG, "-v", "error", "-i", path, "-f", "null", "-"],
                       capture_output=True, text=True, timeout=1800)
    lines = [l for l in (r.stderr or "").strip().splitlines() if l.strip()]
    return lines


def main():
    if len(sys.argv) < 2:
        print("用法: python verify_audio.py <音频文件> [更多文件...]")
        return 1
    rc = 0
    for path in sys.argv[1:]:
        if not os.path.exists(path):
            print("%s 不存在" % path)
            rc = 1
            continue
        info = probe(path)
        st = (info.get("streams") or [{}])[0]
        fmt = info.get("format") or {}
        errs = full_decode(path)
        print("=== %s" % os.path.basename(path))
        print("  格式 %s / %s / %s Hz / %s 声道 / %.2f 秒 / %s 字节" % (
            fmt.get("format_name"), st.get("codec_name"), st.get("sample_rate"),
            st.get("channels"), float(fmt.get("duration") or 0),
            os.path.getsize(path)))
        if errs:
            print("  ✗ 解码错误 %d 行：" % len(errs))
            for l in errs[:5]:
                print("     " + l[:110])
            rc = 2
        else:
            print("  ✓ 全量解码 0 报错")
    return rc


if __name__ == "__main__":
    sys.exit(main())

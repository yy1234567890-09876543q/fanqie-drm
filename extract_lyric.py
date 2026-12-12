"""从扫到的内存块里提取番茄的原生歌词（逐字格式），转成增强型 LRC。

配合 frida/scan_lyric.js：那个脚本扫 lyric_text 的三种字节形态
（明文 / JSON 转义 / UTF-16），每次落盘 40 KB。

内存里可能同时存在好几首歌的歌词（缓存 / 上一首），所以要挑：
    --expect 给一个关键词（比如首句里的几个字），只接受包含它的那块

用法：
    python extract_lyric.py lyric_dump_plain_3.bin -o out.lrc
    python extract_lyric.py dumps/*.bin -o out.lrc --expect 海上的晚霞
"""

import argparse
import glob
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fanqie_lyric as FL  # noqa: E402


def candidates(path):
    """从一块 dump 里找出所有可能的歌词正文。"""
    raw = open(path, "rb").read().decode("utf-8", "replace")
    text = raw.replace('\\"', '"').replace("\\u003c", "<").replace("\\u003e", ">")
    for m in re.finditer(r"(\[\d{2,6},\d{2,6}\].{50,})", text, re.S):
        seg = m.group(1)
        end = seg.find('"')
        if end > 0:
            seg = seg[:end]
        seg = seg.replace("\\n", "\n").replace("\\/", "/")
        lines = FL.parse(seg)
        if len(lines) >= 5:
            yield lines


def main():
    ap = argparse.ArgumentParser(description="内存块 → 番茄原生歌词 LRC")
    ap.add_argument("dumps", nargs="+", help="dump 文件或通配符")
    ap.add_argument("-o", "--out", required=True, help="输出 LRC")
    ap.add_argument("--expect", default="", help="必须包含的关键词（挑对的那块）")
    ap.add_argument("--noscale", action="store_true", default=True,
                    help="写入 [noscale:1]（同源歌词按原速，默认开）")
    args = ap.parse_args()

    files = []
    for pat in args.dumps:
        files.extend(sorted(glob.glob(pat)) if any(c in pat for c in "*?") else [pat])

    best = None
    for f in files:
        for lines in candidates(f):
            first = "".join(c for c, _ in lines[0][1])
            if args.expect and args.expect not in "".join(
                    "".join(c for c, _ in ln[1]) for ln in lines):
                continue
            span = FL.span_ms(lines) / 1000
            if best is None or len(lines) > len(best[2]):
                best = (f, first, lines, span)
        if best:
            break

    if not best:
        print("没找到歌词（试试换 --expect 关键词，或让 App 先播一遍）")
        return 1

    f, first, lines, span = best
    body = FL.to_lrc(lines)
    if args.noscale:
        body = "[noscale:1]\n" + body
    open(args.out, "w", encoding="utf-8").write(body)
    print("取自 %s" % os.path.basename(f))
    print("  %d 行 / %.1f 秒 / 逐字 %d 个" % (
        len(lines), span, sum(len(c) for _, c in lines)))
    print("  首句: %s" % first[:30])
    print("已写入 %s" % args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

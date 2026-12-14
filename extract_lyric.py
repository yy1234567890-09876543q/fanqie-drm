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
    ap.add_argument("--duration", type=float, default=0.0,
                    help="音频时长（秒）；给了就挑跨度最接近的那块，避免抓到别的歌的歌词")
    ap.add_argument("--noscale", action="store_true", default=True,
                    help="写入 [noscale:1]（同源歌词按原速，默认开）")
    args = ap.parse_args()

    files = []
    for pat in args.dumps:
        files.extend(sorted(glob.glob(pat)) if any(c in pat for c in "*?") else [pat])

    best = None
    for f in files:
        for lines in candidates(f):
            text_all = "".join("".join(c for c, _ in ln[1]) for ln in lines)
            if args.expect and args.expect not in text_all:
                continue
            span = FL.span_ms(lines) / 1000
            if args.duration > 0:
                # 跨度必须落在音频时长合理范围内（歌词通常比音频短一点）
                score = abs(span - args.duration * 0.93)
                if span > args.duration * 1.15:
                    continue
            else:
                score = -len(lines)            # 没给时长就选行数最多的
            if best is None or score < best[0]:
                best = (score, f, "".join(c for c, _ in lines[0][1]), lines, span)
        if best and args.duration <= 0:
            break

    if not best:
        print("没找到合适的歌词（试试换 --expect，或给 --duration）")
        return 1

    _, f, first, lines, span = best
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

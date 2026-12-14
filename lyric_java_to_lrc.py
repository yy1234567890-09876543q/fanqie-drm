"""把 java_dump2.js 的日志（L| / C| 行）转成增强型 LRC（逐字标记）。

L|行号|时间ms|是否头部|文本
C|行号|字起始ms|字时长ms|字

输出：
    [mm:ss.mmm]<mm:ss.mmm>字<mm:ss.mmm>字...
"""

import argparse
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")


def fmt(ms):
    ms = int(ms)
    return "%02d:%02d.%03d" % (ms // 60000, (ms // 1000) % 60, ms % 1000)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--keep-headers", action="store_true")
    args = ap.parse_args()

    lines = {}
    order = []
    chars = {}
    for raw in open(args.log, encoding="utf-8", errors="replace"):
        raw = raw.rstrip("\n")
        if raw.startswith("L|"):
            p = raw.split("|", 4)
            if len(p) < 5:
                continue
            idx, t, hdr, text = int(p[1]), int(p[2]), p[3] == "1", p[4]
            lines[idx] = (t, hdr, text)
            order.append(idx)
            chars.setdefault(idx, [])
        elif raw.startswith("C|"):
            p = raw.split("|", 4)
            if len(p) < 5:
                continue
            idx, st, du, ch = int(p[1]), int(p[2]), int(p[3]), p[4]
            chars.setdefault(idx, []).append((st, du, ch))

    out = []
    for idx in sorted(order):
        t, hdr, text = lines[idx]
        if not args.keep_headers and re.match(
                r"^\s*(作词|作曲|编曲|制作|混音|录音|和声|母带|监制|吉他|贝斯|鼓|OP|SP|发行|出品|统筹|企划|原唱|翻唱|策划|录音师)",
                text):
            continue
        if not text.strip():
            continue
        cs = sorted(chars.get(idx) or [], key=lambda x: x[0])
        if cs:
            body = "".join("<%s>%s" % (fmt(st), ch) for st, du, ch in cs)
        else:
            body = text
        out.append("[%s]%s" % (fmt(t), body))

    if not out:
        print("没有可用行")
        return 1
    open(args.out, "w", encoding="utf-8").write("[noscale:1]\n" + "\n".join(out))
    print("写入 %d 行 → %s" % (len(out), args.out))
    print(" 首:", out[0][:70])
    print(" 末:", out[-1][:70])
    return 0


if __name__ == "__main__":
    sys.exit(main())

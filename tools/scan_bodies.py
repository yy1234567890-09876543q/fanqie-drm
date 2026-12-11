"""扫描 bodies 目录，列出所有 "spade_a + main_url + 时长" 候选，方便挑歌。
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BODIES = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(HERE), "bodies")


def main():
    if not os.path.isdir(BODIES):
        print("没有 bodies 目录:", BODIES)
        return
    total = 0
    for fn in sorted(os.listdir(BODIES)):
        p = os.path.join(BODIES, fn)
        if not os.path.isfile(p):
            continue
        t = open(p, "rb").read().decode("utf-8", "replace").replace('\\"', '"')
        if "spade_a" not in t:
            continue
        spades = re.findall(r'"spade_a":"([^"]+)"', t)
        urls = re.findall(r'"main_url":"(https://[^"]+)"', t)
        durs = re.findall(r'"video_duration"\s*:\s*([0-9.]+)', t)
        for i, s in enumerate(spades):
            d = durs[i] if i < len(durs) else "?"
            u = urls[i][:70] if i < len(urls) else "-"
            print("%s #%d  dur=%-8s  spade=%s...  %s" % (fn, i, d, s[:18], u))
            total += 1
    print("共 %d 条候选" % total)


if __name__ == "__main__":
    main()

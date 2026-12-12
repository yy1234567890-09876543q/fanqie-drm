"""把番茄畅听自带的歌词转成增强型 LRC（带逐字时间戳）。

番茄的 lyric_text 格式：
    [14240,3230]<0,240,0>落<240,230,0>叶<800,390,0>随...
    行首 [起始毫秒, 时长毫秒]，后面每个字前面挂 <相对偏移毫秒, 字时长, 未知>

转出来的 LRC：
    [00:14.240]<00:14.240>落<00:14.480>叶<00:15.040>随...
播放器认 <mm:ss.xxx> 这种逐字标记，所以高亮是字字精确的。

用法：
    python fanqie_lyric.py <抓到的响应.bin> <输出.lrc>
"""

import json
import re
import sys

LINE = re.compile(r"\[(\d+),(\d+)\]")
CHAR = re.compile(r"<(-?\d+),(\d+),(-?\d+)>")


def ms_to_stamp(ms):
    ms = max(0, int(ms))
    return "%02d:%02d.%03d" % (ms // 60000, (ms // 1000) % 60, ms % 1000)


def parse(lyric_text):
    """返回 [(start_ms, [(char, abs_ms), ...]), ...]"""
    out = []
    for raw in lyric_text.splitlines():
        raw = raw.strip()
        if not raw:
            continue
        m = LINE.match(raw)
        if not m:
            continue
        start = int(m.group(1))
        body = raw[m.end():]
        chars = []
        pos = 0
        cur = start
        while pos < len(body):
            cm = CHAR.match(body, pos)
            if cm:
                cur = start + int(cm.group(1))
                pos = cm.end()
                continue
            # 普通字符（含标点）
            chars.append((body[pos], cur))
            pos += 1
        if chars:
            out.append((start, chars))
    return out


def to_lrc(lines, headers=None, offset_tag=None):
    buf = []
    if headers:
        for h in headers:
            buf.append("[00:00.000] " + h)
    for start, chars in lines:
        # 中文/日文逐字标记会让文件很啰嗦，这里只在「字间有明显停顿」或「非空白字」上打标记
        seg = []
        for ch, t in chars:
            seg.append("<%s>%s" % (ms_to_stamp(t), ch))
        buf.append("[%s]%s" % (ms_to_stamp(start), "".join(seg)))
    return "\n".join(buf) + "\n"


def extract(body_path):
    raw = open(body_path, "rb").read()
    txt = raw.decode("utf-8", "replace")
    try:
        d = json.loads(txt)
    except Exception:
        # 可能是被截断的中间态，粗暴抓 lyric_text
        m = re.search(r'"lyric_text":"(.*?)","lyric_type"', txt, re.S)
        if not m:
            return None, None
        text = m.group(1).encode().decode("unicode_escape")
        return text, []
    data = d.get("data") or {}
    lst = data.get("lyric_info_list") or []
    if not lst:
        return None, None
    it = lst[0]
    return it.get("lyric_text") or "", it.get("extra_lyric_headers") or []


def span_ms(lines):
    if not lines:
        return 0
    start, chars = lines[-1]
    return chars[-1][1] if chars else start


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return
    body, out = sys.argv[1], sys.argv[2]
    text, headers = extract(body)
    if not text:
        print("没找到 lyric_text")
        return
    lines = parse(text)
    if not lines:
        print("解析出 0 行")
        return
    lrc = to_lrc(lines, headers)
    open(out, "w", encoding="utf-8").write(lrc)
    print("写出 %s：%d 行，跨度 %.1f 秒，逐字标记 %d 个" % (
        out, len(lines), span_ms(lines) / 1000.0,
        sum(len(c) for _, c in lines)))


if __name__ == "__main__":
    main()

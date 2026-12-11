"""CENC (ISO/IEC 23001-7) 逐样本解密：AES-CTR。

字节系音频用的是 `cenc-aes-ctr`：
  - moov/trak/mdia/minf/stbl/senc  里每样本一个 IV（通常 8 字节，取 saiz 的 default_sample_info_size）
  - stsz / stco / stsc 决定每个样本在文件里的偏移和长度
  - 每个样本独立用 AES-CTR 解密，计数器初值 = IV 补零到 16 字节

不做 subsample 拆分（音频没有 subsample）。
"""

import struct

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

CONTAINERS = {
    "moov", "trak", "mdia", "minf", "stbl", "stsd", "sinf", "schi",
    "mvex", "edts", "dinf", "udta", "wave", "meta",
}


def boxes(buf, start=0, end=None):
    if end is None:
        end = len(buf)
    i = start
    out = []
    while i + 8 <= end:
        size = struct.unpack(">I", buf[i:i + 4])[0]
        typ = buf[i + 4:i + 8].decode("latin1", "replace")
        hdr = 8
        if size == 1:
            size = struct.unpack(">Q", buf[i + 8:i + 16])[0]
            hdr = 16
        elif size == 0:
            size = end - i
        if size < hdr or i + size > end:
            break
        out.append((typ, i, size, hdr))
        i += size
    return out


def find(buf, path):
    cur = [(0, len(buf))]
    node = None
    for name in path:
        nxt = []
        for (s, e) in cur:
            for (typ, off, size, hdr) in boxes(buf, s, e):
                if typ == name:
                    node = (off, size, hdr)
                    nxt.append((off + hdr, off + size))
        if not nxt:
            return None
        cur = nxt
    return node


def parse_sample_tables(buf):
    stsz = find(buf, ["moov", "trak", "mdia", "minf", "stbl", "stsz"])
    stco = find(buf, ["moov", "trak", "mdia", "minf", "stbl", "stco"])
    stsc = find(buf, ["moov", "trak", "mdia", "minf", "stbl", "stsc"])
    senc = find(buf, ["moov", "trak", "mdia", "minf", "stbl", "senc"])
    saiz = find(buf, ["moov", "trak", "mdia", "minf", "stbl", "saiz"])
    if not (stsz and stco and stsc):
        raise RuntimeError("缺少 stsz/stco/stsc，不是可解析的 MP4")

    # ---- 样本大小 ----
    s_off = stsz[0] + stsz[2]
    default_size = struct.unpack(">I", buf[s_off + 4:s_off + 8])[0]
    count = struct.unpack(">I", buf[s_off + 8:s_off + 12])[0]
    if default_size:
        sizes = [default_size] * count
    else:
        sizes = []
        p = s_off + 12
        for _ in range(count):
            sizes.append(struct.unpack(">I", buf[p:p + 4])[0])
            p += 4

    # ---- chunk 偏移 ----
    c_off = stco[0] + stco[2]
    n_chunks = struct.unpack(">I", buf[c_off + 4:c_off + 8])[0]
    chunk_offsets = []
    p = c_off + 8
    for _ in range(n_chunks):
        chunk_offsets.append(struct.unpack(">I", buf[p:p + 4])[0])
        p += 4

    # ---- sample-to-chunk ----
    sc_off = stsc[0] + stsc[2]
    n_entries = struct.unpack(">I", buf[sc_off + 4:sc_off + 8])[0]
    entries = []
    p = sc_off + 8
    for _ in range(n_entries):
        entries.append(struct.unpack(">III", buf[p:p + 12]))
        p += 12

    sample_offsets = []
    si = 0
    for ci in range(1, n_chunks + 1):
        spc = 1
        for (fc, s_, _sd) in entries:
            if ci >= fc:
                spc = s_
        if si >= len(sizes):
            break
        off = chunk_offsets[ci - 1]
        for _ in range(spc):
            if si >= len(sizes):
                break
            sample_offsets.append(off)
            off += sizes[si]
            si += 1

    # ---- 每样本 IV ----
    ivs = []
    if senc:
        o = senc[0] + senc[2]
        flags = struct.unpack(">I", buf[o:o + 4])[0] & 0xFFFFFF
        n = struct.unpack(">I", buf[o + 4:o + 8])[0]
        p = o + 8
        iv_size = 8
        if saiz:
            so = saiz[0] + saiz[2]
            if buf[so + 5]:
                iv_size = buf[so + 5]
        subsample = bool(flags & 2)
        for _ in range(n):
            ivs.append(buf[p:p + iv_size])
            p += iv_size
            if subsample:
                cnt = struct.unpack(">H", buf[p:p + 2])[0]
                p += 2 + cnt * 6

    return sizes, sample_offsets, ivs


def decrypt(inp, outp, key_hex):
    """就地解密整个文件并写出，返回样本数。"""
    buf = bytearray(open(inp, "rb").read())
    sizes, offsets, ivs = parse_sample_tables(bytes(buf))
    key = bytes.fromhex(key_hex)
    if not ivs:
        raise RuntimeError("没找到 senc（可能未加密）")

    for i, (off, size) in enumerate(zip(offsets, sizes)):
        iv = ivs[i] if i < len(ivs) else ivs[-1]
        iv16 = (iv + b"\x00" * 16)[:16]
        c = Cipher(algorithms.AES(key), modes.CTR(iv16)).decryptor()
        buf[off:off + size] = c.update(bytes(buf[off:off + size])) + c.finalize()

    open(outp, "wb").write(bytes(buf))
    return len(sizes)


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 4:
        print("用法: python cenc.py <加密.mp4> <输出.mp4> <key_hex>")
        raise SystemExit(1)
    n = decrypt(sys.argv[1], sys.argv[2], sys.argv[3])
    print("已解密 %d 个样本 -> %s" % (n, sys.argv[2]))

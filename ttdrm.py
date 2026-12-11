"""TT DRM 密钥派生（字节系播放器 libttmplayer.so / libttffmpeg.so 的 decryption_key 还原）。

依据对 libttmplayer.so 的逆向还原：
    [Java]  TTVideoEngineImpl._doParseIPAddress()
              -> mMediaPlayer.setStringOption(144, videoInfo.getValueStr(5))   # spadea
    [native] ff_demuxer_android.cpp setOptions()
              key = derive(spadea, authKey(opt 462), authIdx(opt 471), flag(默认 0))
              av_dict_set(opts, "decryption_key", key, 0)

返回的 decryption_key 是十六进制字符串（16 或 32 字节），供 CENC 解密使用。
"""

import base64
import hashlib


def _popcount(i: int) -> int:
    return bin(i).count("1")


def _delta(i: int, flag: int) -> int:
    return (21 + _popcount(i)) if flag else -(21 + _popcount(i))


def derive_key(spade_b64: str, auth_key: str = "", auth_idx: int = 0, flag: int = 0):
    """从 spade_a 派生 decryption_key。

    返回 (key_hex | None, 说明)
    """
    b = base64.b64decode(spade_b64)
    n = len(b)

    v = b[0] ^ b[1] ^ b[2]
    head_len = v - ord("0")
    tail_len = n - v + 47
    if not (0 < head_len <= 8 and 0 < tail_len <= n):
        return None, "参数越界 head_len=%d tail_len=%d" % (head_len, tail_len)

    # 版本标记：末尾 head_len 字节异或同一个 key 字节
    k = b[n - head_len - 2] ^ b[n - head_len - 1]
    head = bytes(x ^ k for x in b[n - head_len:])
    tail = b[1:1 + tail_len]
    is_v2 = head in (b"app_v2", b"web_v2")

    data = bytearray(tail)
    if is_v2:
        # V2 先交换相邻字节对
        for i in range(0, len(data) - 1, 2):
            data[i], data[i + 1] = data[i + 1], data[i]

    out = bytearray()
    for i in range(len(data)):
        # 哨兵：b[-2] = 0xFA, b[-1] = 0x55
        bm2 = data[i - 2] if i >= 2 else (0xFA if i == 0 else 0x55)
        bm1 = data[i - 1] if i >= 1 else 0x55
        d = _delta(i, flag)
        if is_v2:
            out.append(((data[i] ^ bm2) - bm1 + d) & 0xFF)
        else:
            out.append(((data[i] ^ bm2) + d) & 0xFF)

    try:
        ver_len = int(chr(out[0]), 16)
    except Exception:
        ver_len = 1

    out1 = bytes(out[1:len(out) - ver_len]).decode("latin1")
    out2 = bytes(out[len(out) - ver_len:]).decode("latin1")

    # out2 == "2" 且 authKey 非空：AES-256-GCM 包一层，需要再解
    if out2 == "2" and auth_key:
        gcm_key = hashlib.md5((auth_key + str(auth_idx)).encode()).hexdigest()
        return gcm_key, "gcm-v2"

    if all(c in "0123456789abcdefABCDEF" for c in out1) and len(out1) in (32, 64):
        return out1, "v1-direct"

    return None, "解析失败 out1=%r out2=%r" % (out1, out2)


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("用法: python ttdrm.py <spade_a 的 base64>")
        raise SystemExit(1)
    key, how = derive_key(sys.argv[1])
    print("decryption_key =", key)
    print("方式 =", how)

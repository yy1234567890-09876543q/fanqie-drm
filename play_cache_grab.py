"""从番茄的「播放地址磁盘缓存」里按 item_id 取音源（最可靠的配对方式）。

App 会把每次播放地址（含 spade_a / main_url / gear_des_key）写到：

    /data/data/com.xs.fm/files/play_address_disk_cache/prefix_public_music/<hash>

一个文件里含 item_id + duration + spade_a + main_url，**能和歌词对象的 musicId 对上**。
不用抓内存、也不用猜时长。

用法：
    python play_cache_grab.py --item-id 7644169073273621528 --name 年轮
    python play_cache_grab.py --list            # 只列出缓存里有哪些条目
"""

import argparse
import re
import subprocess
import sys

ADB = r"D:\leidian\LDPlayer14\adb.exe"
DEV = "127.0.0.1:5555"
CACHE_DIR = "/data/data/com.xs.fm/files/play_address_disk_cache/prefix_public_music"


def sh(cmd, t=90):
    try:
        return subprocess.run([ADB, "-s", DEV, "shell", cmd], capture_output=True,
                              text=True, timeout=t).stdout
    except Exception:
        return ""


def list_cache():
    out = sh("su -c 'ls -lt %s | head -20'" % CACHE_DIR)
    print(out)


def dump_all(tmp="/sdcard/_pc_all.bin"):
    sh("su -c 'cat %s/* > %s 2>/dev/null'" % (CACHE_DIR, tmp))
    return tmp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--item-id", default="")
    ap.add_argument("--name", required=True)
    ap.add_argument("--song-dir", required=True)
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    if args.list:
        list_cache()
        return 0

    # 把目录里所有缓存拼起来（每个都含 item_id）
    sh("su -c 'cat %s/* > /sdcard/_pc_all.bin 2>/dev/null'" % CACHE_DIR)
    subprocess.run([ADB, "-s", DEV, "pull", "/sdcard/_pc_all.bin",
                    args.song_dir + r"\_pc_all.bin"], capture_output=True)
    print("已拉取缓存总包")

    path = args.song_dir + r"\_pc_all.bin"
    raw = open(path, "rb").read()
    txt = raw.decode("latin1")
    if args.item_id:
        print("check item_id=%s in cache: %s" % (args.item_id, args.item_id in txt))

    r = subprocess.run([sys.executable, "-X", "utf8",
                        r"D:\Elysia_deepseek\fanqie-drm\from_dump.py",
                        path, "-o", args.name, "--song-dir", args.song_dir],
                       capture_output=True, text=True, timeout=900)
    print(r.stdout[-1500:] if r.stdout else r.stderr[-500:])
    return 0


if __name__ == "__main__":
    sys.exit(main())

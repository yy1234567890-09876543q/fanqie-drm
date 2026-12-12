"""用 frida 起/挂番茄畅听，加载指定 hook 脚本，并把 send() 的内存块落盘。

两种模式：
    spawn   —— 冷启动 App（推荐，hook 最全；会重启 App）
    attach  —— 挂到已经在跑的进程（不重启，但早期 hook 可能错过）

用法：
    python run_session.py spawn  --js ../frida/dump_playinfo.js --out ./dumps --seconds 240
    python run_session.py attach --js ../frida/scan_lyric.js    --out ./dumps --seconds 60

依赖：pip install frida ；设备上跑 frida-server
"""

import argparse
import io
import os
import sys
import time

import frida

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

DEFAULT_DEVICE = os.environ.get("FRIDA_DEVICE", "127.0.0.1:27042")
DEFAULT_PKG = os.environ.get("FANQIE_PKG", "com.xs.fm")


def connect(addr):
    return frida.get_device_manager().add_remote_device(addr)


def load(dev, js_path, out_dir, pkg, mode):
    src = open(js_path, encoding="utf-8").read()
    os.makedirs(out_dir, exist_ok=True)
    saved = []

    if mode == "spawn":
        pid = dev.spawn([pkg])
        print("spawn pid=%d" % pid, flush=True)
        sess = dev.attach(pid)
    else:
        target = None
        try:
            for p in dev.enumerate_processes():
                if (p.name or "") == pkg:
                    target = p
                    break
        except Exception as e:
            print("枚举进程失败（frida-server 可能受限）: %r" % (e,))
        if not target:
            print("没找到 %s 进程，先手动打开 App，或改用 spawn 模式" % pkg)
            return 1
        print("attach pid=%d" % target.pid, flush=True)
        sess = dev.attach(target.pid)

    sc = sess.create_script(src)

    def on_message(msg, data):
        if isinstance(msg, dict) and msg.get("type") == "send":
            payload = msg.get("payload") or {}
            tag = str(payload.get("tag", "dump"))
            path = os.path.join(out_dir, "%s_%s.bin" % (os.path.splitext(os.path.basename(js_path))[0], tag))
            raw = payload.get("data")
            if raw:
                open(path, "wb").write(bytes(raw))
                saved.append(path)
                print("  落盘 %s (%d 字节)" % (os.path.basename(path), len(raw)), flush=True)
        else:
            print("  [msg] %s" % (str(msg)[:200],), flush=True)

    sc.on("message", on_message)
    sc.load()
    if mode == "spawn":
        dev.resume(pid)
        print("resumed", flush=True)
    return 0


def main():
    ap = argparse.ArgumentParser(description="frida 会话：起 App + 落盘内存块")
    ap.add_argument("mode", choices=["spawn", "attach"])
    ap.add_argument("--js", required=True, help="要加载的 hook 脚本")
    ap.add_argument("--out", default="dumps", help="落盘目录")
    ap.add_argument("--device", default=DEFAULT_DEVICE, help="frida-server 地址")
    ap.add_argument("--pkg", default=DEFAULT_PKG, help="包名")
    ap.add_argument("--seconds", type=int, default=180, help="保持会话多少秒")
    args = ap.parse_args()

    dev = connect(args.device)
    rc = load(dev, args.js, args.out, args.pkg, args.mode)
    if rc:
        return rc
    t0 = time.time()
    while time.time() - t0 < args.seconds:
        time.sleep(1)
    print("会话结束（%d 秒）" % args.seconds)
    return 0


if __name__ == "__main__":
    sys.exit(main())

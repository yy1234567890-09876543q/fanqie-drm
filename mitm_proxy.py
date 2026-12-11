"""透明 TLS 中间人代理：为抓播放接口的响应而生。

特点：
  - 同时支持 CONNECT 代理 和 iptables REDIRECT 过来的裸 TLS（靠 SNI 回调换证书）
  - 响应体自动 de-chunk + gunzip 后落盘到 bodies/，便于离线找 spade_a / main_url

用法：
    python mitm_proxy.py gen-ca      # 第一次：生成 CA（ca.crt / ca.key）
    python mitm_proxy.py run         # 启动，默认 0.0.0.0:8903

    # 拿到 ca.crt 后，把它当系统证书塞进被测设备（Android 需 root），
    # 详见 docs/setup-android.md
"""

import datetime
import gzip
import os
import socket
import ssl
import sys
import threading
import zlib

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

HERE = os.path.dirname(os.path.abspath(__file__))
CA_KEY = os.path.join(HERE, "ca.key")
CA_CRT = os.path.join(HERE, "ca.crt")
LEAF_DIR = os.path.join(HERE, "leaf")
LOG = os.path.join(HERE, "urls.log")
BODIES = os.path.join(HERE, "bodies")
PORT = int(os.environ.get("MITM_PORT", "8903"))
BUF = 65536
# 只对这些域名的响应落盘（按需改）
INTEREST = tuple(os.environ.get("MITM_INTEREST", "novelfm.com,novelfmpic.com,ydycdn,byteimg").split(","))

_LOCK = threading.Lock()
_CA_KEY = None
_CA_CRT = None
TL = threading.local()
_seq = [0]


def log(line):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")
    print(line, flush=True)


def gen_ca():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "CN"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "MITM Lab"),
        x509.NameAttribute(NameOID.COMMON_NAME, "MITM Root CA"),
    ])
    now = datetime.datetime.utcnow()
    cert = (x509.CertificateBuilder()
            .subject_name(name).issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    with open(CA_KEY, "wb") as f:
        f.write(key.private_bytes(serialization.Encoding.PEM,
                                  serialization.PrivateFormat.TraditionalOpenSSL,
                                  serialization.NoEncryption()))
    with open(CA_CRT, "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))
    print("CA 已生成:", CA_CRT)


def load_ca():
    global _CA_KEY, _CA_CRT
    with open(CA_KEY, "rb") as f:
        _CA_KEY = serialization.load_pem_private_key(f.read(), password=None)
    with open(CA_CRT, "rb") as f:
        _CA_CRT = x509.load_pem_x509_certificate(f.read())


def android_cert_name():
    """给出 Android 系统证书目录要求的 <hash>.0 文件名。"""
    import hashlib
    with open(CA_CRT, "rb") as f:
        cert = x509.load_pem_x509_certificate(f.read())
    h = hashlib.md5(cert.subject.public_bytes()).digest()
    return "%08x.0" % int.from_bytes(h[:4], "little")


def leaf_for(host):
    key_path = os.path.join(LEAF_DIR, host + ".key")
    crt_path = os.path.join(LEAF_DIR, host + ".crt")
    with _LOCK:
        if os.path.exists(key_path) and os.path.exists(crt_path):
            return crt_path, key_path
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        now = datetime.datetime.utcnow()
        cert = (x509.CertificateBuilder()
                .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)]))
                .issuer_name(_CA_CRT.subject)
                .public_key(key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(now - datetime.timedelta(days=1))
                .not_valid_after(now + datetime.timedelta(days=365))
                .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
                .sign(_CA_KEY, hashes.SHA256()))
        with open(key_path, "wb") as f:
            f.write(key.private_bytes(serialization.Encoding.PEM,
                                      serialization.PrivateFormat.TraditionalOpenSSL,
                                      serialization.NoEncryption()))
        with open(crt_path, "wb") as f:
            f.write(cert.public_bytes(serialization.Encoding.PEM))
        return crt_path, key_path


def _sni_cb(sslobj, name, ctx0):
    try:
        crt, key = leaf_for(name)
        c2 = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        c2.load_cert_chain(crt, key)
        sslobj.context = c2
        TL.host = name
    except Exception as e:
        log("[SNI_CB_ERR] %r" % (e,))


def pipe(a, b):
    try:
        while True:
            d = a.recv(BUF)
            if not d:
                break
            b.sendall(d)
    except Exception:
        pass
    finally:
        try:
            b.shutdown(socket.SHUT_WR)
        except Exception:
            pass


def recv_head(sock):
    buf = b""
    while b"\r\n\r\n" not in buf:
        try:
            c = sock.recv(BUF)
        except Exception:
            return None, b""
        if not c:
            return None, b""
        buf += c
        if len(buf) > 262144:
            break
    head, _, rest = buf.partition(b"\r\n\r\n")
    return head, rest


def dechunk(data):
    out = b""
    i = 0
    while i < len(data):
        j = data.find(b"\r\n", i)
        if j < 0:
            break
        try:
            size = int(data[i:j].split(b";")[0].strip(), 16)
        except Exception:
            break
        if size == 0:
            break
        out += data[j + 2:j + 2 + size]
        i = j + 2 + size + 2
    return out if out else data


def save_body(host, reqline, resp_head, body):
    if not host or not any(h in host for h in INTEREST):
        return
    if len(body) > 8 * 1024 * 1024:
        return
    try:
        head_txt = resp_head.decode("latin1").lower()
        chunked = "transfer-encoding:" in head_txt and "chunked" in head_txt
        data = dechunk(body) if chunked else body
        if data[:2] == b"\x1f\x8b":
            try:
                data = gzip.decompress(data)
            except Exception:
                pass
        elif "content-encoding: deflate" in head_txt:
            try:
                data = zlib.decompress(data)
            except Exception:
                pass

        os.makedirs(BODIES, exist_ok=True)
        _seq[0] += 1
        fn = os.path.join(BODIES, "%04d_%s.bin" % (_seq[0], host.replace(".", "_")))
        with open(fn, "wb") as f:
            f.write(data)

        txt = data.decode("utf-8", "replace")
        if "spade" in txt or "main_url" in txt:
            log("[HIT] %s  %s  -> %s" % (host, reqline, os.path.basename(fn)))
    except Exception as e:
        log("[save_err] %r" % (e,))


def handle_http(tls, host, port):
    head, rest = recv_head(tls)
    if head is None:
        return
    line = head.decode("latin1").split("\r\n")[0]
    log("[HTTPS] %s  %s" % (host, line))

    up = socket.create_connection((host, port), timeout=20)
    uctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    uctx.check_hostname = False
    uctx.verify_mode = ssl.CERT_NONE
    uctx.set_alpn_protocols(["http/1.1"])
    try:
        ups = uctx.wrap_socket(up, server_hostname=host)
    except Exception as e:
        log("[UP_FAIL] %s %r" % (host, e))
        return

    ups.sendall(head + b"\r\n\r\n" + rest)

    rhead, rrest = recv_head(ups)
    if rhead is None:
        return
    hdr = rhead.decode("latin1")
    clen = None
    chunked = False
    for l in hdr.split("\r\n"):
        ll = l.lower()
        if ll.startswith("content-length:"):
            try:
                clen = int(l.split(":", 1)[1].strip())
            except Exception:
                clen = None
        if ll.startswith("transfer-encoding:") and "chunked" in ll:
            chunked = True

    if not ((clen is not None and clen <= 8 * 1024 * 1024) or chunked):
        tls.sendall(rhead + b"\r\n\r\n" + rrest)
        t1 = threading.Thread(target=pipe, args=(tls, ups), daemon=True)
        t2 = threading.Thread(target=pipe, args=(ups, tls), daemon=True)
        t1.start(); t2.start(); t1.join(); t2.join()
        return

    body = rrest
    if clen is not None:
        while len(body) < clen:
            d = ups.recv(BUF)
            if not d:
                break
            body += d
    else:
        while b"\r\n0\r\n\r\n" not in body and len(body) < 8 * 1024 * 1024:
            d = ups.recv(BUF)
            if not d:
                break
            body += d

    save_body(host, line, rhead, body)
    tls.sendall(rhead + b"\r\n\r\n" + body)
    t1 = threading.Thread(target=pipe, args=(tls, ups), daemon=True)
    t2 = threading.Thread(target=pipe, args=(ups, tls), daemon=True)
    t1.start(); t2.start(); t1.join(); t2.join()
    try:
        ups.close()
    except Exception:
        pass


def serve_tls(conn, host, port):
    crt, key = leaf_for(host or "localhost")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(crt, key)
    ctx.sni_callback = _sni_cb
    try:
        tls = ctx.wrap_socket(conn, server_side=True)
        host = getattr(TL, "host", None) or host
    except Exception as e:
        log("[TLS_FAIL] %s %r" % (host, e))
        return
    handle_http(tls, host, port)
    try:
        tls.close()
    except Exception:
        pass


def handle(conn, addr):
    try:
        conn.settimeout(30)
        first = conn.recv(BUF, socket.MSG_PEEK)
        if first[:1] == b"\x16":            # 裸 TLS（iptables 重定向过来）
            serve_tls(conn, None, 443)
            return
        head, rest = recv_head(conn)
        if head is None:
            return
        lines = head.decode("latin1").split("\r\n")
        method, target, version = lines[0].split(" ", 2)
        if method.upper() == "CONNECT":
            host, _, port = target.partition(":")
            conn.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            serve_tls(conn, host, int(port or 443))
            return

        host = None
        path = target
        for l in lines[1:]:
            if l.lower().startswith("host:"):
                host = l.split(":", 1)[1].strip()
        log("[HTTP] %s %s" % (host, path))
        if not host:
            return
        up = socket.create_connection((host, 80), timeout=20)
        up.sendall((method + " " + path + " " + version + "\r\n" +
                    "\r\n".join(lines[1:]) + "\r\n\r\n").encode("latin1") + rest)
        t1 = threading.Thread(target=pipe, args=(conn, up), daemon=True)
        t2 = threading.Thread(target=pipe, args=(up, conn), daemon=True)
        t1.start(); t2.start(); t1.join(); t2.join()
        up.close()
    except Exception as e:
        try:
            log("[ERR] %r" % (e,))
        except Exception:
            pass
    finally:
        try:
            conn.close()
        except Exception:
            pass


def run():
    load_ca()
    os.makedirs(LEAF_DIR, exist_ok=True)
    os.makedirs(BODIES, exist_ok=True)
    open(LOG, "w", encoding="utf-8").close()
    log("MITM LISTENING 0.0.0.0:%d" % PORT)
    log("Android 系统证书文件名: %s" % android_cert_name())
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", PORT))
    srv.listen(300)
    while True:
        c, a = srv.accept()
        threading.Thread(target=handle, args=(c, a), daemon=True).start()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "gen-ca":
        gen_ca()
        load_ca()
        print("Android 证书名:", android_cert_name())
    else:
        run()

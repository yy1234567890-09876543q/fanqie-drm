# 抓包环境准备（Android，需 root）

以下步骤在 **雷电模拟器 14（Android 14，自带 root）** 上实测通过。真机同理，只要拿到 root。

## 1. 生成 CA

```bash
python mitm_proxy.py gen-ca
```

输出会给出 Android 需要的证书文件名，形如 `20a272ec.0`（subject 的 MD5 前 4 字节小端十六进制 + `.0`）。

## 2. 把 CA 装成系统证书

Android 7 起，应用默认不信任**用户证书**，必须塞进系统证书区。
Android 14 的系统证书在 APEX 里（只读挂载），做法是 **tmpfs 覆盖**：

```bash
adb root

# 备份现有证书
adb shell "rm -rf /data/local/tmp/cacerts; mkdir -p /data/local/tmp/cacerts; \
           cp /apex/com.android.conscrypt/cacerts/* /data/local/tmp/cacerts/"

# 推入我们的 CA（文件名换成 gen-ca 给出的那个）
adb push ca.crt /data/local/tmp/cacerts/20a272ec.0

# 用 tmpfs 覆盖原目录，再全部拷回去
adb shell "mount -t tmpfs tmpfs /apex/com.android.conscrypt/cacerts"
adb shell "cp /data/local/tmp/cacerts/* /apex/com.android.conscrypt/cacerts/"
adb shell "chmod 644 /apex/com.android.conscrypt/cacerts/*"
adb shell "chown root:root /apex/com.android.conscrypt/cacerts/*"
```

> tmpfs 覆盖 **重启后失效**，每次重启设备都要重做这一步。

## 3. 让流量强制走代理

很多字节系 App 会忽略系统代理设置，所以用 `iptables` 透明劫持，
再用 `adb reverse` 把设备本地端口转回电脑（绕开防火墙）：

```bash
# 电脑上启动代理
python mitm_proxy.py run            # 监听 0.0.0.0:8903

# 设备上：把 443 全部重定向到本地 8903，并封掉 UDP/443 逼它走 TCP（QUIC 抓不到）
adb reverse tcp:8903 tcp:8903
adb shell "iptables -t nat -A OUTPUT -p tcp --dport 443 -j REDIRECT --to-ports 8903"
adb shell "iptables -A OUTPUT -p udp --dport 443 -j REJECT"

# 收工时清理
adb shell "iptables -t nat -D OUTPUT -p tcp --dport 443 -j REDIRECT --to-ports 8903"
adb shell "iptables -D OUTPUT -p udp --dport 443 -j REJECT"
adb reverse --remove-all
```

## 4. 抓

打开 App 播放一首歌，`bodies/` 里会出现响应体；`urls.log` 里出现 `[HIT]` 就说明抓到了：

```
[HIT] api5-sinfonlineb.novelfm.com  POST /novelfm/playerapi/...  -> 0003_api5-sinfonlineb_novelfm_com.bin
```

## 常见问题

| 现象 | 原因 |
|---|---|
| `[TLS_FAIL] ... CERTIFICATE_UNKNOWN` | CA 没装上，或 App 做了证书固定（部分接口固定了就解不了，play 接口一般没有） |
| `urls.log` 全空 | 系统代理被忽略 → 用第 3 步的 iptables 透明劫持 |
| 抓到的 body 是乱码 | 是 HTTP chunked + gzip 双层，`mitm_proxy.py` 已自动处理；用别的工具要自己 dechunk |
| 播放没声音 | 封了 UDP/443 后个别 CDN 回退慢，等几秒或换一首 |

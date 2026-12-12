// 番茄/字节系：Java + Native 双路去证书锁定

function log(m) {
    console.log(m);
    try {
        Java.perform(function () {
            Java.use("android.util.Log").v("WHALE_UNPIN", String(m));
        });
    } catch (e) { }
}

// ---------- Native: libttboringssl ----------
function hookCallback(cb) {
    try {
        var f = new NativeFunction(cb, "int", ["pointer", "pointer"]);
        Interceptor.attach(f, {
            onLeave: function (retval) { retval.replace(0); }
        });
    } catch (e) { log("[-] hookCallback " + e); }
}

function waitModule(name, cb, n) {
    n = n || 0;
    var m = Process.findModuleByName(name);
    if (m) { cb(m); return; }
    if (n > 6000) { log("[-] 等不到 " + name); return; }
    setTimeout(function () { waitModule(name, cb, n + 1); }, 200);
}

waitModule("libttboringssl.so", function (lib) {
    log("[+] 找到 libttboringssl.so @" + lib.base);
    ["SSL_CTX_set_custom_verify", "SSL_CTX_set_verify"].forEach(function (name) {
        try {
            var addr = Module.getExportByName(lib.name, name);
            if (name === "SSL_CTX_set_custom_verify") {
                var orig = new NativeFunction(addr, "void", ["pointer", "int", "pointer"]);
                Interceptor.replace(addr, new NativeCallback(function (ctx, mode, cb) {
                    log("[+] SSL_CTX_set_custom_verify 被接管");
                    hookCallback(cb);
                    orig(ctx, mode, cb);
                }, "void", ["pointer", "int", "pointer"]));
            } else {
                Interceptor.attach(addr, {
                    onEnter: function (args) { args[1] = ptr(0); }   // SSL_VERIFY_NONE
                });
            }
            log("[+] hooked " + name);
        } catch (e) { log("[-] " + name + " " + e); }
    });
});

// ---------- Native: 通用 boringssl / cronet ----------
["libssl.so", "libcronet.so", "libconscrypt_jni.so"].forEach(function (mod) {
    waitModule(mod, function (lib) {
        ["SSL_CTX_set_custom_verify", "SSL_CTX_set_verify"].forEach(function (name) {
            try {
                var addr = Module.getExportByName(lib.name, name);
                Interceptor.attach(addr, { onEnter: function (args) { args[1] = ptr(0); } });
                log("[+] " + lib.name + " " + name);
            } catch (e) { }
        });
    }, 0);
});

// ---------- Java ----------
Java.perform(function () {
    try {
        var X509TrustManager = Java.use("javax.net.ssl.X509TrustManager");
        var SSLContext = Java.use("javax.net.ssl.SSLContext");
        var TM = Java.registerClass({
            name: "com.whale.TrustAll2",
            implements: [X509TrustManager],
            methods: {
                checkClientTrusted: function () { },
                checkServerTrusted: function () { },
                getAcceptedIssuers: function () { return []; }
            }
        });
        var tms = [TM.$new()];
        var init = SSLContext.init.overload("[Ljavax.net.ssl.KeyManager;",
            "[Ljavax.net.ssl.TrustManager;", "java.security.SecureRandom");
        init.implementation = function (km, t, sr) {
            init.call(this, km, tms, sr);
        };
        log("[+] SSLContext.init");
    } catch (e) { log("[-] SSLContext " + e); }

    try {
        var TMI = Java.use("com.android.org.conscrypt.TrustManagerImpl");
        if (TMI.checkTrustedRecursive) {
            TMI.checkTrustedRecursive.implementation = function () {
                return Java.use("java.util.ArrayList").$new();
            };
            log("[+] checkTrustedRecursive");
        }
        if (TMI.verifyChain) {
            TMI.verifyChain.implementation = function () { return arguments[0]; };
            log("[+] verifyChain");
        }
    } catch (e) { log("[-] Conscrypt " + e); }

    try {
        var Pinner = Java.use("okhttp3.CertificatePinner");
        Pinner.check.overload("java.lang.String", "java.util.List").implementation = function () { };
        log("[+] okhttp3 CertificatePinner");
    } catch (e) { }
});

log("[*] unpin2 装载完成");

// ---------- 诊断：延迟列出所有 ssl/网络相关模块 ----------
setTimeout(function () {
    try {
        var mods = Process.enumerateModules().filter(function (m) {
            return /ssl|tls|ttnet|boring|cronet|quic/i.test(m.name);
        });
        mods.forEach(function (m) { log("[mod] " + m.name + " @" + m.base); });
        log("[mod] 共 " + mods.length + " 个 / 全部 " + Process.enumerateModules().length);
    } catch (e) { log("[mod] 枚举失败 " + e); }
}, 6000);
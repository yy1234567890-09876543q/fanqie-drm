// 只 dump「真正的 encrypt_info」块：命中 spade_a 后再看后面有没有 encryption_method
function log(s) { console.log(typeof s === "string" ? s : String(s)); }
var dumped = 0;

function tail(addr, len) {
    try {
        var b = new Uint8Array(Memory.readByteArray(addr, len));
        var s = "";
        for (var i = 0; i < b.length; i++) {
            var c = b[i];
            s += (c >= 32 && c < 127) ? String.fromCharCode(c) : ".";
        }
        return s;
    } catch (e) { return ""; }
}

function scanOnce(tag) {
    if (dumped >= 8) return;
    Process.enumerateRanges("r--").forEach(function (r) {
        if (dumped >= 8) return;
        try {
            var res = Memory.scanSync(r.base, r.size, "73 70 61 64 65 5f 61");
            res.forEach(function (mm) {
                if (dumped >= 8) return;
                var ahead = tail(mm.address, 400);
                if (ahead.indexOf("encryption_method") < 0) return;
                try {
                    var buf = Memory.readByteArray(mm.address.sub(2200), 8000);
                    dumped++;
                    send({ tag: tag + "_" + dumped, data: Array.from(new Uint8Array(buf)) }, null);
                } catch (e) { }
            });
        } catch (e) { }
    });
    if (dumped) log("[scan " + tag + "] 累计 " + dumped);
}

var n = 0;
var timer = setInterval(function () {
    n++;
    scanOnce("t" + n);
    if (n >= 60 || dumped >= 8) clearInterval(timer);
}, 6000);
log("[*] dumper2 ready");

// 精准找歌词正文：扫 lyric_text 的三形态（明文 / 转义 / UTF-16），命中就 dump 一大段
function log(s) { console.log(typeof s === "string" ? s : String(s)); }
var n = 0;

var PATTERNS = [
    { name: "plain", hex: "6c 79 72 69 63 5f 74 65 78 74 22 3a 22 5b" },              // lyric_text":"[
    { name: "esc", hex: "6c 79 72 69 63 5f 74 65 78 74 5c 22 3a 5c 22 5b" },          // lyric_text\":\"[
    { name: "u16", hex: "6c 00 79 00 72 00 69 00 63 00 5f 00 74 00 65 00 78 00 74 00" } // UTF-16 lyric_text
];

function scanOnce(tag) {
    if (n >= 24) return;
    Process.enumerateRanges("r--").forEach(function (r) {
        if (n >= 24) return;
        PATTERNS.forEach(function (p) {
            if (n >= 24) return;
            try {
                var res = Memory.scanSync(r.base, r.size, p.hex);
                res.forEach(function (m) {
                    if (n >= 24) return;
                    try {
                        var buf = Memory.readByteArray(m.address.sub(200), 40000);
                        n++;
                        send({ tag: p.name + "_" + n, data: Array.from(new Uint8Array(buf)) }, null);
                        log("hit " + p.name + " #" + n);
                    } catch (e) { }
                });
            } catch (e) { }
        });
    });
    log("[scan " + tag + "] 累计 " + n);
}

var i = 0;
var timer = setInterval(function () {
    i++;
    scanOnce("t" + i);
    if (i >= 40 || n >= 24) clearInterval(timer);
}, 6000);
log("[*] lyric scanner ready");

// 按 musicId 导出指定 LyricInfo 的全部行 + 逐字
var WANT_ID = null;

rpc.exports.setId = function (id) {
    WANT_ID = String(id);
    console.log("want " + WANT_ID);
};

Java.perform(function () {
    var LineCls = Java.use("com.dragon.read.music.util.lrc.LyricLineInfo");
    var TripleCls = Java.use("kotlin.Triple");
    var JList = Java.use("java.util.List");

    function readLine(ln) {
        var fs = Java.cast(ln, LineCls).getClass().getDeclaredFields();
        var t = 0, txt = "", ci = null;
        for (var k = 0; k < fs.length; k++) {
            var f = fs[k];
            f.setAccessible(true);
            var nm = f.getName(), v = null;
            try { v = f.get(ln); } catch (e) { }
            if (nm === "time") t = Number(v);
            else if (nm === "text") txt = String(v);
            else if (nm === "charInfoList") ci = v;
        }
        var chars = [];
        if (ci) {
            try {
                var cl = Java.cast(ci, JList);
                var cn = cl.size();
                for (var j = 0; j < cn; j++) {
                    var t3 = Java.cast(cl.get(j), TripleCls);
                    chars.push([Number(t3.getFirst()), Number(t3.getSecond()), String(t3.getThird())]);
                }
            } catch (e) { }
        }
        return [t, txt, chars];
    }

    rpc.exports.dump = function () {
        var hit = 0;
        Java.choose("com.dragon.read.music.util.lrc.LyricInfo", {
            onMatch: function (inst) {
                var mid = "";
                try { mid = String(inst.musicId.value); } catch (e) { return; }
                if (WANT_ID && mid !== WANT_ID) return;
                hit++;
                if (hit > 1) return;
                var ll;
                try { ll = Java.cast(inst.lineList.value, JList); } catch (e) { return; }
                var n = ll.size();
                send({ head: { musicId: mid, lines: n } });
                for (var i = 0; i < n; i++) {
                    var r = readLine(ll.get(i));
                    send({ line: "L|" + i + "|" + r[0] + "|0|" + r[1] });
                    for (var j = 0; j < r[2].length; j++) {
                        send({ line: "C|" + i + "|" + r[2][j][0] + "|" + r[2][j][1] + "|" + r[2][j][2] });
                    }
                }
                console.log("DUMPED " + n);
            },
            onComplete: function () { if (!hit) console.log("NOMATCH"); }
        });
    };
});

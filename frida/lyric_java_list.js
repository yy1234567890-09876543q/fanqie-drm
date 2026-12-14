// 列出所有 LyricInfo 实例：musicId / 行数 / 第一句非头部歌词，用来挑对的那一个
Java.perform(function () {
    var LineCls = Java.use("com.dragon.read.music.util.lrc.LyricLineInfo");
    var JList = Java.use("java.util.List");

    function readLine(ln) {
        var fs = Java.cast(ln, LineCls).getClass().getDeclaredFields();
        var t = 0, txt = "";
        for (var k = 0; k < fs.length; k++) {
            var f = fs[k];
            f.setAccessible(true);
            var nm = f.getName(), v = null;
            try { v = f.get(ln); } catch (e) { }
            if (nm === "time") t = Number(v);
            else if (nm === "text") txt = String(v);
        }
        return [t, txt];
    }

    Java.choose("com.dragon.read.music.util.lrc.LyricInfo", {
        onMatch: function (inst) {
            var mid = "", n = 0, first = "", ok = false;
            try { mid = String(inst.musicId.value); } catch (e) { }
            try {
                var ll = Java.cast(inst.lineList.value, JList);
                n = ll.size();
                for (var i = 0; i < Math.min(n, 8); i++) {
                    var r = readLine(ll.get(i));
                    if (r[1] && !/^(作词|作曲|编曲|制作)/.test(r[1])) { first = r[1]; ok = true; break; }
                }
            } catch (e) { }
            send({ info: { musicId: mid, lines: n, first: first } });
        },
        onComplete: function () { console.log("LIST DONE"); }
    });
});

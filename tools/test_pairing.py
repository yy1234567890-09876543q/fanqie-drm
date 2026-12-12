"""from_dump.py 的配对逻辑单测：造一段转义过的内存 JSON，看能不能正确配对。"""
import importlib.util
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")
spec = importlib.util.spec_from_file_location(
    "fd", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "from_dump.py"))
fd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fd)

# 模拟内存里的样子：双引号转义、& 写成 \\u0026、main_url 与 spade_a 隔着 encrypt_info
fake = (
    'xxx\\"video_list\\":[{\\"main_url\\":\\"https://v5.example.com/a.mp4?a=1\\\\u0026b=2\\",'
    '\\"backup_url\\":\\"https://v3.example.com/a.mp4\\",'
    '\\"video_meta\\":{\\"quality\\":\\"highest\\"},\\"encrypt_info\\":{\\"encrypt\\":true,'
    '\\"kid\\":\\"abc\\",\\"spade_a\\":\\"AAAA1111BBBB2222CCCC\\",'
    '\\"encryption_method\\":\\"cenc-aes-ctr\\"},'
    '\\"gear_des_key\\":\\"0:M4A|1:audio_encrypt|5:highest\\"},'
    '{\\"main_url\\":\\"https://v5.example.com/b.mp4\\",'
    '\\"encrypt_info\\":{\\"spade_a\\":\\"DDDD3333EEEE4444FFFF\\"},'
    '\\"gear_des_key\\":\\"5:medium\\"}]'
)

ps = fd.pairs(fake)
print("配对数:", len(ps))
for url, spade, gear in ps:
    print("  url =", url)
    print("  spade =", spade, " gear =", gear)

assert len(ps) == 2, "应该配出 2 组"
assert ps[0][1] == "AAAA1111BBBB2222CCCC"
assert ps[0][2].endswith("highest")
assert "&b=2" in ps[0][0], "\\u0026 应该被还原成 &"

ps.sort(key=lambda t: 0 if "highest" in t[2] else 1)
assert ps[0][1] == "AAAA1111BBBB2222CCCC", "highest 应该排在前面"
print("\n✓ 配对、反转义、音质排序都正确")

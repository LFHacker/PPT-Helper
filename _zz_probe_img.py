# -*- coding: utf-8 -*-
"""Probe which Chinese image search JSON endpoints work from this host."""
import sys, io, json, urllib.parse, urllib.request
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

def get(url, timeout=25):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "*/*",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": "https://pic.sogou.com/"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")

q = "张掖鼓楼"

# 1) Sogou napi
try:
    u = ("https://pic.sogou.com/napi/pc/searchList?mode=1&start=0&xml_len=10&query="
         + urllib.parse.quote(q))
    t = get(u)
    print("SOGOU len", len(t))
    d = json.loads(t)
    items = (d.get("data") or {}).get("items") or []
    print("  items", len(items))
    for it in items[:4]:
        print("   ", it.get("width"), "x", it.get("height"), str(it.get("picUrl"))[:90])
except Exception as e:
    print("SOGOU FAIL", repr(e)[:200])

# 2) Baidu acjson
try:
    u = ("https://image.baidu.com/search/acjson?tn=resultjson_com&logid=1&ipn=rj&ct=201326592"
         "&is=&fp=result&queryWord=" + urllib.parse.quote(q) +
         "&word=" + urllib.parse.quote(q) + "&pn=0&rn=10&gsm=1e")
    t = get(u)
    print("BAIDU len", len(t))
    d = json.loads(t)
    items = [x for x in (d.get("data") or []) if x]
    print("  items", len(items))
    for it in items[:4]:
        print("   ", it.get("width"), "x", it.get("height"),
              "thumb:", str(it.get("thumbURL"))[:70],
              "| mid:", str(it.get("middleURL"))[:60])
except Exception as e:
    print("BAIDU FAIL", repr(e)[:200])

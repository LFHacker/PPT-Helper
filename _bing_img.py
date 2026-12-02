# -*- coding: utf-8 -*-
"""Bing image search -> download candidates for visual review."""
import sys, io, os, json, re, html, urllib.parse, urllib.request, time
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

ROOT = r"D:\0.computer\1.Python\ppt-helper\work26-baiyi-qilian"
RAW = os.path.join(ROOT, "images", "raw")
os.makedirs(RAW, exist_ok=True)
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

QUERIES = {
    "gulou":    "张掖鼓楼 甘州",
    "qilian":   "祁连山 雪山 张掖 肃南",
    "fuyintang": "张掖 福音堂医院 旧址",
    "memorial": "高金城烈士纪念馆 张掖",
    "yugu":     "裕固族 服饰 肃南",
    "grass":    "肃南 祁连山 草原 牧群",
    "shiliu":   "石榴 果实 树枝",
    "xilujun":  "西路军 纪念馆 雕塑 张掖",
}

def fetch(url, timeout=25, ref=None):
    h = {"User-Agent": UA, "Accept": "*/*",
         "Accept-Language": "zh-CN,zh;q=0.9"}
    if ref:
        h["Referer"] = ref
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

def bing_images(q, count=8):
    url = ("https://cn.bing.com/images/search?q=" + urllib.parse.quote(q) +
           "&first=1&count=35&qft=+filterui:imagesize-large")
    try:
        page = fetch(url, 30).decode("utf-8", "ignore")
    except Exception as e:
        print("SEARCH FAIL", q, e)
        return []
    out = []
    for m in re.finditer(r'm="(\{[^"]*?\})"', page):
        try:
            d = json.loads(html.unescape(m.group(1)))
        except Exception:
            continue
        u = d.get("murl")
        if not u:
            continue
        out.append({"murl": u, "turl": d.get("turl"), "purl": d.get("purl"),
                    "title": d.get("t", "")[:80], "query": q})
        if len(out) >= count * 3:
            break
    return out

def try_download(url, dst, ref=None):
    try:
        data = fetch(url, 30, ref)
        if len(data) < 25000:
            return False
        open(dst, "wb").write(data)
        return True
    except Exception:
        return False

manifest = []
if os.path.exists(os.path.join(RAW, "manifest.json")):
    manifest = json.load(open(os.path.join(RAW, "manifest.json"), encoding="utf-8"))
have = {(m["role"], m["file"]) for m in manifest}

for role, q in QUERIES.items():
    cands = bing_images(q, 8)
    print(f"\n{role}: {len(cands)} urls")
    n = 0
    for c in cands:
        if n >= 6:
            break
        idx = sum(1 for m in manifest if m["role"] == role)
        fn = f"{role}_{idx:02d}.jpg"
        if (role, fn) in have:
            continue
        dst = os.path.join(RAW, fn)
        if not try_download(c["murl"], dst, c.get("purl")):
            continue
        try:
            from PIL import Image
            im = Image.open(dst)
            w, h = im.size
            if w < 640 or h < 420:
                os.remove(dst)
                continue
        except Exception:
            try: os.remove(dst)
            except Exception: pass
            continue
        rec = dict(c)
        rec["query"] = q
        rec["role"] = role
        rec["file"] = fn
        manifest.append(rec)
        n += 1
        print(f"   + {fn} {w}x{h} {c['murl'][:80]}")
        time.sleep(0.3)
    json.dump(manifest, open(os.path.join(RAW, "manifest.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

print("\ntotal", len(manifest))

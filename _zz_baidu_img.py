# -*- coding: utf-8 -*-
"""Download image candidates from Baidu image search for visual review."""
import sys, io, os, json, re, urllib.parse, urllib.request, time
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
from PIL import Image

ROOT = r"D:\0.computer\1.Python\ppt-helper\work26-baiyi-qilian"
RAW = os.path.join(ROOT, "images", "raw")
os.makedirs(RAW, exist_ok=True)
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

QUERIES = {
    "gulou":     "张掖鼓楼 镇远楼",
    "qilian":    "祁连山 雪山 肃南",
    "fuyintang": "福音堂医院 张掖 旧址",
    "memorial":  "高金城烈士纪念馆",
    "yugu":      "裕固族 传统服饰",
    "grass":     "祁连山 草原 雪山 牛羊",
    "shiliu":    "石榴 树枝 果实",
}

def get(url, timeout=25, referer=None):
    h = {"User-Agent": UA, "Accept": "*/*", "Accept-Language": "zh-CN,zh;q=0.9"}
    if referer:
        h["Referer"] = referer
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

def baidu(q, n=30):
    u = ("https://image.baidu.com/search/acjson?tn=resultjson_com&logid=1&ipn=rj"
         "&ct=201326592&is=&fp=result&queryWord=" + urllib.parse.quote(q) +
         "&word=" + urllib.parse.quote(q) + f"&pn=0&rn={n}&gsm=1e")
    t = get(u, 30, "https://image.baidu.com/").decode("utf-8", "ignore")
    d = json.loads(t)
    out = []
    for it in (d.get("data") or []):
        if not it:
            continue
        th = it.get("thumbURL") or it.get("middleURL")
        if not th:
            continue
        out.append({"thumb": th, "mid": it.get("middleURL"),
                    "w": it.get("width"), "h": it.get("height"),
                    "from": (it.get("fromPageTitleEnc") or "")[:80]})
    return out

manifest = []
for role, q in QUERIES.items():
    try:
        cands = baidu(q)
    except Exception as e:
        print(role, "SEARCH FAIL", repr(e)[:120]); continue
    print(f"\n{role}: {len(cands)} cands  q={q}")
    n = 0
    for c in cands:
        if n >= 8:
            break
        try:
            w, h = int(c["w"] or 0), int(c["h"] or 0)
        except Exception:
            w = h = 0
        if w and (w < 700 or w / max(h, 1) < 0.55):
            continue
        idx = sum(1 for m in manifest if m["role"] == role)
        fn = f"{role}_{idx:02d}.jpg"
        dst = os.path.join(RAW, fn)
        ok = False
        for url in [c["thumb"], c.get("mid") or ""]:
            if not url:
                continue
            try:
                data = get(url, 30, "https://image.baidu.com/")
                if len(data) < 22000:
                    continue
                open(dst, "wb").write(data)
                im = Image.open(dst)
                if im.width < 600:
                    continue
                ok = True
                break
            except Exception:
                continue
        if not ok:
            try: os.remove(dst)
            except Exception: pass
            continue
        manifest.append(dict(role=role, file=fn, query=q, url=c["thumb"],
                             w=im.width, h=im.height, title=c["from"]))
        n += 1
        print(f"   + {fn} {im.width}x{im.height}")
        time.sleep(0.25)

json.dump(manifest, open(os.path.join(RAW, "manifest.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("\ntotal", len(manifest))

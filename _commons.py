# -*- coding: utf-8 -*-
"""Search Wikimedia Commons for licensed photos and download candidates.

Usage: python _commons.py
Writes chosen candidate thumbnails to <out>/raw/ and a manifest.json with
license metadata, then builds a contact sheet.
"""
import sys, io, os, json, urllib.parse, urllib.request, time
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

OUT = r"D:\0.computer\1.Python\ppt-helper\work26-baiyi-qilian\images"
RAW = os.path.join(OUT, "raw")
os.makedirs(RAW, exist_ok=True)
API = "https://commons.wikimedia.org/w/api.php"
UA = "ppt-helper/1.0 (presentation image sourcing; contact: local)"

QUERIES = {
    "gulou":       ["Zhangye Drum Tower", "Zhangye city", "Zhangye"],
    "qilian":      ["Qilian Mountains", "Qilian Shan snow", "Zhangye Qilian"],
    "fuyintang":   ["Zhangye church", "Zhangye Ganzhou old town", "Zhangye street"],
    "memorial":    ["Zhangye West Route Army memorial", "Gaotai West Route Army memorial", "Zhangye memorial hall"],
    "yugu":        ["Yugur", "Yugur people", "Sunan Yugur"],
    "pomegranate": ["Pomegranate fruit", "Pomegranate tree branch"],
    "hexi":        ["Hexi Corridor", "Gansu grassland horse", "Sunan grassland"],
}

def api(params):
    params = dict(params)
    params.setdefault("format", "json")
    url = API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8"))

OK_LIC = ("cc0", "public domain", "cc by", "cc-by", "pd")

def search(q, limit=12):
    d = api({"action": "query", "generator": "search", "gsrsearch": f"filetype:bitmap {q}",
             "gsrnamespace": "6", "gsrlimit": limit, "prop": "imageinfo",
             "iiprop": "url|size|extmetadata", "iiurlwidth": 1800})
    return list((d.get("query") or {}).get("pages", {}).values())

def license_of(meta):
    em = meta.get("extmetadata", {})
    short = (em.get("LicenseShortName", {}) or {}).get("value", "")
    return short

def strip_tags(s):
    import re
    return re.sub(r"<[^>]+>", "", s or "").strip()

results = {}
for role, qs in QUERIES.items():
    got = []
    for q in qs:
        try:
            pages = search(q)
        except Exception as e:
            print("ERR", q, e); continue
        for p in pages:
            ii = (p.get("imageinfo") or [{}])[0]
            if not ii.get("thumburl"):
                continue
            lic = license_of(ii)
            low = lic.lower()
            if not any(k in low for k in OK_LIC):
                continue
            em = ii.get("extmetadata", {})
            got.append({
                "title": p.get("title"),
                "w": ii.get("width"), "h": ii.get("height"),
                "thumb": ii.get("thumburl"),
                "page": ii.get("descriptionurl"),
                "license": lic,
                "artist": strip_tags((em.get("Artist", {}) or {}).get("value", "")),
                "query": q,
            })
        time.sleep(0.4)
    # de-dup by title
    seen, uniq = set(), []
    for g in got:
        if g["title"] in seen:
            continue
        seen.add(g["title"]); uniq.append(g)
    results[role] = uniq[:14]
    print(f"{role}: {len(uniq)} candidates")

json.dump(results, open(os.path.join(RAW, "candidates.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)

# download first N of each role for visual review
N = 8
manifest = []
for role, items in results.items():
    for i, g in enumerate(items[:N]):
        fn = f"{role}_{i:02d}.jpg"
        dst = os.path.join(RAW, fn)
        try:
            req = urllib.request.Request(g["thumb"], headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r, open(dst, "wb") as f:
                f.write(r.read())
            g["file"] = fn
            manifest.append(dict(g, role=role, file=fn))
        except Exception as e:
            print("DL ERR", fn, e)
        time.sleep(0.2)

json.dump(manifest, open(os.path.join(RAW, "manifest.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("downloaded", len(manifest))

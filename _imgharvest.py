import urllib.parse, urllib.request, re, json, ssl, os, hashlib, sys
ctx=ssl.create_default_context(); ctx.check_hostname=False; ctx.verify_mode=ssl.CERT_NONE
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
def bing(q,count=60):
    url="https://cn.bing.com/images/async?q="+urllib.parse.quote(q)+"&first=0&count=%d&mkt=zh-CN&adlt=off"%count
    req=urllib.request.Request(url, headers={"User-Agent":UA})
    return urllib.request.urlopen(req, timeout=30, context=ctx).read().decode("utf-8","ignore")
def parse(html):
    out=[]
    for m in re.finditer(r'murl&quot;:&quot;(.*?)&quot;', html):
        u=m.group(1).replace("\\/","/")
        out.append(u)
    if not out:
        for m in re.finditer(r'"murl":"(.*?)"', html):
            out.append(m.group(1).replace("\\/","/"))
    return out
q=sys.argv[1]; tag=sys.argv[2]; lim=int(sys.argv[3]) if len(sys.argv)>3 else 24
d=os.path.join("work13","高金城_白衣秉丹心","images_raw",tag)
os.makedirs(d,exist_ok=True)
urls=parse(bing(q))
seen=set(); got=0; idx=0
for u in urls:
    if got>=lim: break
    idx+=1
    if u in seen: continue
    seen.add(u)
    try:
        req=urllib.request.Request(u, headers={"User-Agent":UA,"Referer":"https://cn.bing.com/"})
        data=urllib.request.urlopen(req, timeout=20, context=ctx).read()
        if len(data)<20000: continue
        h=hashlib.md5(data).hexdigest()[:8]
        ext=".jpg" if not u.lower().endswith(".png") else ".png"
        p=os.path.join(d,"%s_%02d_%s%s"%(tag,got,h,ext))
        open(p,"wb").write(data); got+=1
    except Exception as e:
        pass
print("query",q,"urls",len(urls),"downloaded",got)

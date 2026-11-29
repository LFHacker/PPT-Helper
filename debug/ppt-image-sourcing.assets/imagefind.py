#!/usr/bin/env python3
"""imagefind —— 图片层统一入口：找 → 找对 → 下载 → 登记 → 机检。

补的三件事（对应 2026-11-06 盘点里缺的三项）：
1. **必须查图**：`plan` 生成每页的配图要求，`check` 对"该有图却没图"直接报错；
2. **必须用图**：`check` 同时验"图与页主题对不对得上"，不达标即 error，而不是 warnings；
3. **找得对**：`rank` 给出 0~1 的可解释相关度分数（词元命中 + 实体门 + 降权词），低于阈值淘汰。

设计约束：
- **首选源 = 自建图片采集 API（rescollection）**：两步调用（先搜数量拿 search_id，再按索引区间取图），
  返回真实授权元数据（license.spdx / creator / source_url），所以图能合法标成 no-attribution；
- 兜底源 **360 / Bing / 搜狗**（免 key）：中文本地题材（某县某校某会议）只有网页里有，
  但授权不可核实，一律落 `manual`；Pexels / Pixabay 需要 key（配了就用，没配就跳过并说明）；
- ⚠️ Openverse / Wikimedia **直连**在本网络不可用（DNS/超时），所以走 API 取它们，别直连；
- 产出清单字段与 ppt-master 的 `image_sources.json` 完全兼容，便于交给它的 SVG 流程；
- 只用标准库 + Pillow（读尺寸、拼联系表）。

**视觉筛选**（治"AI 拿到一堆网址乱挑"）：
    shortlist 把前 N 张缩略图拼成一张**编号联系表**，模型只读一张图就能逐格判定；
    选中后用 `pick --from-shortlist ... --index N` 按编号下载原图，索引不会错位。

用法：
    python imagefind.py lint-query "基层党建 宣传"            # 先诊断查询词能不能用
    python imagefind.py shortlist "great wall china" --slide 03 --purpose 封面 --count 9 -o images
    python imagefind.py pick --from-shortlist images/_shortlist/03/shortlist.json --index 4 \\
        --name 03_cover.jpg --slide 03 -o images
    python imagefind.py search "思政课 课堂" --count 8
    python imagefind.py pick "思政课 课堂" --name 03_classroom.jpg --slide 03 -o images
    python imagefind.py plan --pages 12 --need 1,3,4,9 --out image_plan.json
    python imagefind.py check --plan image_plan.json --images images
"""

from __future__ import annotations

import argparse

# Windows 系统目录一律走环境变量（不写死盘符；2026-11-29 换机修复）
def _sys_dir(name: str, env: str = "WINDIR") -> Path:
    """Windows 系统目录：一律从环境变量取，拿不到才用 %SystemDrive% 拼。"""
    root = os.environ.get(env) or os.environ.get("SystemRoot")
    if not root:
        root = str(os.environ.get("SystemDrive", "C:")) + "\\Windows"
    return Path(root) / name
import hashlib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")

# ---- 自建图片采集 API（用户服务器）--------------------------------------------
# 文档：https://api-rescollection.l-f-cloud.online/docx
# 两步：GET /v1?q=… 拿 count+search_id（有效期 600s）→ GET /v1?search_id=…&fetch=true&range=a,b
# ⚠ 地址在**调用时**解析（不是 import 时固化），否则 DSH_IMAGE_API 只能在启动前设置，
#   换实例/跑测试都得改代码。
RC_DEFAULT_BASE = "https://api-rescollection.l-f-cloud.online"
RC_BASE = (os.environ.get("DSH_IMAGE_API") or RC_DEFAULT_BASE).rstrip("/")
# 可重试的 API 业务码：1200 图源暂不可用 / 1300 频率限制 / 1500 服务内部错误
RC_RETRY_CODES = {1200, 1300, 1500}
# search_id 的有效期（秒），API 文档写 600；取略保守的值做"剩余时间"提示
RC_SESSION_TTL = 600

# 抽象口号词：图库里没有对应画面，写进查询只会召回声情画意的垃圾图
VAGUE_WORDS = ("坚持", "伟大", "精神", "新征程", "新起点", "高质量", "深入", "贯彻", "贯彻落",
               "砥砺", "奋进", "赓续", "赋能", "引领", "构建", "格局", "体系", "统筹", "推进",
               "落实", "要求", "意义", "使命", "担当", "初心", "磅礴", "擘画", "赓续",
               "abstract", "concept", "business", "success", "teamwork", "innovation",
               "future", "technology", "background")
# 页面角色 → 查询该怎么写（写进 SKILL.md 的是同一张表，这里是机读版）
ROLE_QUERY_HINTS = {
    "cover": "一个具体场景/地标/实物 + 地点，构图能压大片留白给标题",
    "section": "同一主体的另一个视角或细节，与封面成系列但不重复",
    "content": "这条内容真正在讲的那个东西（工具、动作、人物身份、场所）",
    "ending": "开阔/收束感的空间、天空、道路、人群背影",
}
# 技能包硬底线 A4：这几类页面必须有图。要豁免必须在 image_plan 里写 exempt_reason。
# ⚠ 与 ppt-pipeline.assets/flowcheck.py 的同名常量必须一致
#   （new/tests/test_image_a4.py 有断言守着；改一处必须改两处）。
IMAGE_REQUIRED_ROLES = {"cover": "封面", "section": "章节页", "ending": "结尾/致谢页",
                        "closing": "结尾/致谢页"}

# ---------------------------------------------------------------- 图片必要性判定
# 依据：拆标杆（朋友那本 22 页）实测 —— 真正配内容图的只有 9 页（41%），满版 5 页（23%），
# **其余 13 页一张内容照片都没有**。放图只有三种理由：
#   atmosphere 靠"感"（封面/章节过场/结尾/引文）→ 满版图 + 可读性处理
#   visual     靠"看见"（人/物/地/机构/产品/文献/数据）→ 卡片或大图 14~35%
#   idea       靠"想通"（关系/意义/特征/原则/流程/对比/总结）→ **不要照片**，用图形
# 判据不许拍脑袋：「看见」与「想通」用词表判，命中哪些词全部打印出来，可复核。
VISUAL_HINTS = (
    # 人
    "人物", "老人", "孩子", "学生", "教师", "老师", "医生", "护士", "志愿者", "骑手",
    "工人", "农民", "牧民", "战士", "红军", "群众", "居民", "队员", "团队",
    # 地
    "城", "市", "县", "村", "乡", "镇", "山", "河", "江", "湖", "桥", "街", "巷",
    "纪念馆", "医院", "学校", "校园", "厂房", "车间", "实验室", "旧址", "遗址", "窑洞",
    "梯田", "田野", "牧场", "沙漠", "草原", "码头",
    # 物/机构/文献
    "实物", "器物", "工具", "设备", "机器", "产品", "货架", "账本", "手稿", "书信",
    "碑", "画像", "照片", "牌匾", "文物", "教材", "文献", "文件", "报告", "批示",
    "病例", "处方", "药箱", "皮筏", "筏子",
)
IDEA_HINTS = (
    "关系", "意义", "内涵", "本质", "特征", "特点", "原则", "规律", "作用", "影响",
    "要求", "路径", "机制", "逻辑", "结构", "体系", "格局", "理念", "启示", "思考",
    "比较", "对比", "分类", "流程", "步骤", "环节", "阶段", "总结", "归纳", "结论",
    "定义", "区别", "联系", "原因", "后果", "趋势", "现状",
)


def judge_necessity(title: str, bullets: list[str], role: str) -> dict:
    """判一页"需不需要图"。

    ⚠ **只有氛围页是机器判定的**（封面/章节/结尾，靠 role，实测标杆 5/5 精确命中）。
    内容页**不做判定** —— 实测词表两头都错：标杆逆向验证只命中 2/5、误报 5；
    换一本真稿（baiyi 20 页）又把 18 页判成"该配图"（90%），因为「城/山/河/学生」
    这类字在中文稿里到处都是。所以内容页要求 agent 逐页表态（necessity + 依据），
    机器只验"有没有表态、是否自洽"。词表只作提示，打印出来供参考，不进判据。
    """
    if role in IMAGE_REQUIRED_ROLES:
        return {"kind": "atmosphere", "needs_image": True,
                "reason": f"{IMAGE_REQUIRED_ROLES[role]}：靠'感'立住，要满版图",
                "hints": [], "matched": []}
    text = " ".join([title or "", *(bullets or [])])
    vis = [w for w in VISUAL_HINTS if w in text]
    idea = [w for w in IDEA_HINTS if w in text]
    hints = []
    if vis:
        hints.append(f"出现具象字眼：{'、'.join(vis[:4])}（若本页靠'看见'成立，就该配图）")
    if idea:
        hints.append(f"出现抽象字眼：{'、'.join(idea[:4])}（若本页靠'想通'成立，用图形别配照片）")
    return {"kind": "", "needs_image": False,
            "reason": "内容页需 agent 表态：necessity=visual（靠看见，配图）或 idea（靠想通，用图形）",
            "hints": hints, "matched": (vis + idea)[:6]}
# 授权：这些 SPDX 视为免署名（CC0 / 公有领域）
NO_ATTR_SPDX = {"cc0-1.0", "cc0", "pdm", "pd", "public-domain", "publicdomain",
                "public domain", "no-known-copyright", "mark"}

# 命中即说明"这不是一张能用的实拍图"
JUNK_WORDS = ("广告", "推广", "logo", "矢量", "素材网", "图标", "插画素材", "表情包", "壁纸站",
              "毕业证", "成绩单", "文凭", "外围", "伴游", "代考", "贷款", "兼职", "微信号")
# 相关性阈值：低于它就不该用在页面上
SCORE_THRESHOLD = 0.30
# 权重：标题里的命中比 URL slug 里的更可信
W_TITLE = 1.0
W_SLUG = 0.55
W_BIGRAM = 0.45


class FindError(RuntimeError):
    """可预期失败：打印原因并非 0 退出。"""


@dataclass
class Candidate:
    title: str
    image_url: str
    page_url: str = ""
    source: str = ""
    width: int = 0
    height: int = 0
    score: float = 0.0
    matched: list[str] = field(default_factory=list)
    rejected: str = ""
    # ---- 授权与出处（自建 API 能给出真实值；网页抓取留空 → 落 manual）----
    origin: str = ""          # 图库内部源：wikimedia / cleveland / wellcome / nasa …
    license_spdx: str = ""    # CC0-1.0 / PD / CC-BY-4.0 …
    license_name: str = ""    # 中文可读名：免版权 / 公有领域 / 署名 …
    license_url: str = ""
    creator: str = ""
    thumb_url: str = ""       # API 缓存的 480px 缩略图（拼联系表用）
    file_url: str = ""        # API 代理原图（绕防盗链）
    api_index: int = 0        # API 索引，1 起；shortlist 的编号与它一致


# ---------------------------------------------------------------- 查询与打分

def tokenize(text: str) -> list[str]:
    """把查询/标题拆成可比的词元。

    中文没有空格，这里不引入分词库：按非字母数字汉字切段，中文段再补二字滑窗（bigram）。
    对 PPT 检索这种短查询，bigram 足够稳，而且完全可解释（命中了哪几个字串能列出来）。
    """
    text = html.unescape(text or "")
    lowered = text.lower()
    tokens: list[str] = []
    for chunk in re.findall(r"[\u4e00-\u9fff]+|[a-z0-9]+", lowered):
        if re.fullmatch(r"[a-z0-9]+", chunk):
            if len(chunk) > 1:
                tokens.append(chunk)
            continue
        if len(chunk) <= 4:
            tokens.append(chunk)
        else:
            # 长中文段：整体 + 二字滑窗（去重保序）
            tokens.append(chunk)
            grams = [chunk[i:i + 2] for i in range(len(chunk) - 1)]
            tokens.extend(grams)
    seen, out = set(), []
    for t in tokens:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def _slug_text(url: str) -> str:
    path = urllib.parse.urlparse(url or "").path
    name = path.rsplit("/", 1)[-1]
    name = re.sub(r"\.(jpe?g|png|webp|gif|bmp)$", "", name, flags=re.I)
    return name.replace("-", " ").replace("_", " ")


def score_candidate(query: str, cand: Candidate) -> tuple[float, list[str]]:
    """可解释的相关度打分（0~1）。

    组成（每一步都能复述）：
    1. **词元命中**：每个查询词元出现在标题记满分、出现在 URL slug 记 0.55、跨字段 bigram 记 0.45；
       词元越长越具体，权重按 `min(len, 4)` 加权（所以「思政课」比二字滑窗更有分量）；
    2. **整句加分**：整句（去空格）出现在标题里 +0.12，出现在 slug 里 +0.06；
    3. **长度扣分**：标题超过 80 字（典型聚合站垃圾标题）−0.05。
    最后归一化到 0~1。返回命中的词元，便于向用户解释"为什么是这张"。
    """
    q_tokens = tokenize(query)
    if not q_tokens:
        return 0.0, []
    title = (cand.title or "").lower()
    slug = _slug_text(cand.image_url).lower()
    phrase = re.sub(r"[^\u4e00-\u9fffa-z0-9]+", "", (query or "").lower())

    total, weight_sum, matched = 0.0, 0.0, []
    for tok in q_tokens:
        weight = min(len(tok), 4)
        weight_sum += weight
        best = 0.0
        if tok in title:
            best = W_TITLE
        elif tok in slug:
            best = W_SLUG
        elif len(tok) == 2 and tok in _slug_text(cand.page_url).lower():
            best = W_BIGRAM
        if best:
            matched.append(tok)
        total += best * weight
    score = total / (weight_sum * W_TITLE) if weight_sum else 0.0

    if phrase and phrase in re.sub(r"[^\u4e00-\u9fffa-z0-9]+", "", title):
        score += 0.12
    elif phrase and phrase in slug:
        score += 0.06
    if len(cand.title or "") > 80:
        score -= 0.05
    return round(max(0.0, min(score, 1.0)), 4), matched


def apply_junk_penalty(cand: Candidate) -> str:
    haystack = f"{cand.title} {cand.page_url}".lower()
    for word in JUNK_WORDS:
        if word in haystack:
            return f"命中降权词「{word}」"
    return ""


def require_terms_ok(groups: list[list[str]] | None, cand: Candidate) -> bool:
    """实体门：每组至少命中一个别名，否则淘汰（防"用错地方/用错对象"的图）。"""
    if not groups:
        return True
    haystack = f"{cand.title} {cand.image_url} {cand.page_url}".lower()
    for group in groups:
        if not any(alias.lower() in haystack for alias in group):
            return False
    return True


# ---------------------------------------------------------------- 检索源

def _http_get(url: str, timeout: int = 25, referer: str = "") -> bytes:
    headers = {"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"}
    if referer:
        headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - 固定白名单源
        return resp.read()


def search_bing(query: str, count: int) -> list[Candidate]:
    """Bing 图片：免 key，国内可达。页面里每个结果是一个 m=" {json} " 属性。"""
    url = ("https://cn.bing.com/images/search?q=" + urllib.parse.quote(query)
           + "&form=HDRSC2&first=1&count=" + str(max(count * 3, 20)))
    html_text = _http_get(url).decode("utf-8", "ignore")
    out: list[Candidate] = []
    for raw in re.findall(r'm="(\{&quot;.*?\})"', html_text):
        try:
            data = json.loads(raw.replace("&quot;", '"'))
        except Exception:  # noqa: BLE001 - 坏块直接跳
            continue
        image_url = data.get("murl")
        if not image_url:
            continue
        out.append(Candidate(
            title=html.unescape(data.get("t") or ""),
            image_url=image_url,
            page_url=data.get("purl") or "",
            source="bing",
        ))
        if len(out) >= count * 3:
            break
    return out


def search_360(query: str, count: int) -> list[Candidate]:
    """360 图片：免 key，中文本地题材命中率最好的一个源（实测临夏教育局官网排第一）。"""
    url = "https://image.so.com/j?q=" + urllib.parse.quote(query) + "&pn=0&rn=30&src=srp"
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://image.so.com/"})
    with urllib.request.urlopen(req, timeout=25) as resp:  # noqa: S310
        payload = json.loads(resp.read().decode("utf-8", "ignore"))
    out: list[Candidate] = []
    for item in payload.get("list") or payload.get("data") or []:
        image_url = item.get("img") or item.get("thumb")
        if not image_url:
            continue
        out.append(Candidate(
            title=html.unescape(item.get("title") or ""),
            image_url=image_url,
            page_url=item.get("link") or item.get("url") or "",
            source="360",
            width=int(item.get("width") or 0),
            height=int(item.get("height") or 0),
        ))
    return out


def search_sogou(query: str, count: int) -> list[Candidate]:
    """搜狗图片：免 key。结果在 pic_url/thumbUrl 字段里。"""
    url = "https://pic.sogou.com/napi/pc/searchList?mode=1&start=0&xml_len=48&query=" + urllib.parse.quote(query)
    payload = json.loads(_http_get(url).decode("utf-8", "ignore"))
    out: list[Candidate] = []
    for item in (payload.get("data", {}) or {}).get("items", []) or []:
        image_url = item.get("picUrl") or item.get("thumbUrl")
        if not image_url:
            continue
        out.append(Candidate(
            title=item.get("title") or "",
            image_url=image_url,
            page_url=item.get("page_url") or item.get("url") or "",
            source="sogou",
        ))
        if len(out) >= count * 3:
            break
    return out


def _keyed_provider(name: str, query: str, count: int, key: str) -> list[Candidate]:
    """Pexels / Pixabay：需要免费 key；没 key 时由调用方跳过。"""
    if name == "pexels":
        url = ("https://api.pexels.com/v1/search?query=" + urllib.parse.quote(query)
               + f"&per_page={min(count * 3, 80)}&orientation=landscape")
        req = urllib.request.Request(url, headers={"Authorization": key, "User-Agent": UA})
        with urllib.request.urlopen(req, timeout=25) as resp:  # noqa: S310
            payload = json.loads(resp.read().decode("utf-8"))
        return [Candidate(title=p.get("alt") or "", image_url=p["src"]["original"],
                          page_url=p.get("url", ""), source="pexels",
                          width=p.get("width", 0), height=p.get("height", 0))
                for p in payload.get("photos", [])]
    if name == "pixabay":
        url = ("https://pixabay.com/api/?key=" + urllib.parse.quote(key)
               + "&q=" + urllib.parse.quote(query) + f"&per_page={min(count * 3, 200)}&image_type=photo")
        payload = json.loads(_http_get(url).decode("utf-8"))
        return [Candidate(title=h.get("tags") or "", image_url=h["largeImageURL"],
                          page_url=h.get("pageURL", ""), source="pixabay",
                          width=h.get("imageWidth", 0), height=h.get("imageHeight", 0))
                for h in payload.get("hits", [])]
    raise FindError(f"未知图库：{name}")


# ---------------------------------------------------------------- 授权判定

def license_tier_for(spdx: str, license_name: str = "") -> tuple[str, str]:
    """把 SPDX 授权标识映射成 ppt-master 认的三档，并给出理由。

    ppt-master 只认 `license_tier ∈ {no-attribution, attribution-required, manual}`，
    并据此决定页面上要不要渲染署名 —— 映射错了就是"该署名的没署名"或"白加一行小字"。
    """
    key = (spdx or "").strip().lower()
    name = license_name or ""
    if key in NO_ATTR_SPDX or "公有领域" in name or "免版权" in name or "public domain" in key:
        return "no-attribution", f"SPDX={spdx or 'PD'}：公有领域/CC0，免署名"
    if key.startswith("cc-by") or key.startswith("cc by") or "署名" in name:
        return "attribution-required", f"SPDX={spdx}：CC 署名协议，页面上必须署名"
    if key:
        return "manual", f"SPDX={spdx}：非标准/受限协议，按人工确认"
    return "manual", "无授权元数据（网页抓取，权利未核实）"


def license_risk(spdx: str) -> str:
    """NC/ND/SA 不是署名问题，是使用范围问题；公开发布前必须由人确认。"""
    key = (spdx or "").upper()
    risks = []
    if "NC" in key:
        risks.append("非商业(NC)")
    if "ND" in key:
        risks.append("禁改(ND)")
    if "SA" in key:
        risks.append("相同方式共享(SA)")
    return "、".join(risks)


def attribution_text_for(cand: "Candidate") -> str:
    """生成一句可上屏的署名：© 作者 / 图源 / 协议。缺项就跳过，不留空括号。"""
    parts = []
    if cand.creator:
        parts.append(f"© {cand.creator}")
    if cand.origin:
        parts.append(cand.origin.capitalize())
    if cand.license_spdx:
        parts.append(cand.license_spdx.upper())
    return " / ".join(parts)


# ---------------------------------------------------------------- 自建图片采集 API

class ResCollection:
    """自建图片采集 API 的薄客户端（用户服务器，免 key）。

    协议要点（都实测过，见 https://api-rescollection.l-f-cloud.online/docx）：
    - 两步：search（只要 count + search_id）→ fetch（range=a,b 含首含尾，索引从 1 起）
    - `fetch=true` 时 `range` 必填，否则 1003；索引 > count 报 1005（响应体里带真实 count）
    - search_id 有效期 600s，过期报 1006；此时必须重新 search
    - 限流 60 次/分钟/IP，超了 429 + code 1300，响应里可能带 retry_after
    """

    def __init__(self, base: str | None = None, timeout: int = 30, retries: int = 2):
        # 每次构造时解析：参数 > 环境变量 > 默认地址（不在 import 时固化）
        self.base = (base or os.environ.get("DSH_IMAGE_API") or RC_DEFAULT_BASE).rstrip("/")
        self.timeout = timeout
        self.retries = retries

    def _request(self, params: dict) -> tuple[int, dict]:
        url = f"{self.base}/v1?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310
                status, body = resp.status, resp.read()
        except urllib.error.HTTPError as exc:  # 4xx/5xx 也要读 body：错误码和 retry_after 在里面
            status, body = exc.code, exc.read()
        except Exception as exc:  # noqa: BLE001 - DNS/超时/TLS
            raise FindError(
                f"连不上图片采集 API（{self.base}）：{exc}\n"
                f"  自检：curl {self.base}/healthz（或用 DSH_IMAGE_API 指向别的实例）"
            ) from exc
        try:
            payload = json.loads(body.decode("utf-8", "ignore"))
        except Exception as exc:  # noqa: BLE001
            raise FindError(f"API 返回的不是 JSON（HTTP {status}）：{body[:160]!r}") from exc
        return status, payload

    def _call(self, params: dict) -> dict:
        last = ""
        for attempt in range(self.retries + 1):
            status, payload = self._request(params)
            code = int(payload.get("code", -1))
            if code == 0:
                return payload.get("data") or {}
            message = str(payload.get("message") or "")
            last = f"code={code} {message}"
            retryable = code in RC_RETRY_CODES or status in (429, 502, 503, 504)
            if retryable and attempt < self.retries:
                wait = float(payload.get("retry_after") or 0) or min(2 ** attempt, 5)
                time.sleep(min(wait, 10))
                continue
            if code == 1006:
                raise FindError("search_id 已过期（有效期 10 分钟）：重跑 shortlist / search 重新搜索")
            if code == 1002:
                raise FindError(f"没有搜到图片：{message or '换更具体的关键词，或去掉 sources 限制'}")
            if code == 1300:
                raise FindError(f"触发 API 频率限制（60 次/分钟/IP）：{message or '等 1 分钟再试'}")
            raise FindError(f"图片采集 API 报错 {last}")
        raise FindError(f"图片采集 API 多次重试仍失败：{last}")

    def search(self, query: str, limit: int = 24, sources: list[str] | None = None) -> dict:
        params: dict = {"q": query, "limit": max(1, min(int(limit), 60))}
        if sources:
            params["sources"] = ",".join(sources)
        return self._call(params)

    def fetch(self, search_id: str, lo: int, hi: int) -> dict:
        return self._call({"search_id": search_id, "fetch": "true",
                           "range": f"{int(lo)},{int(hi)}"})

    def health(self) -> dict:
        with urllib.request.urlopen(f"{self.base}/healthz", timeout=self.timeout) as resp:  # noqa: S310
            return json.loads(resp.read().decode("utf-8", "ignore"))


def collect_rescollection(query: str, count: int, sources: list[str] | None = None,
                          limit: int | None = None) -> tuple[list[Candidate], list[str]]:
    """走自建 API 收候选：一次 search + 一次 fetch（元数据，不含图片二进制）。"""
    client = ResCollection()
    want = int(limit or max(12, min(60, count * 3)))
    first = client.search(query, limit=want, sources=sources)
    total = int(first.get("count") or 0)
    sid = str(first.get("search_id") or "")
    if total <= 0 or not sid:
        raise FindError(f"图片采集 API 没有搜到「{query}」（count=0）")
    notes = [f"rescollection：共 {total} 张（search_id={sid}，{RC_SESSION_TTL // 60} 分钟内有效）"]
    stats = first.get("sources") or []
    if stats:
        notes.append("  图源分布：" + " ".join(f"{s.get('id')}={s.get('count')}" for s in stats))
    hi = min(total, want)
    data = client.fetch(search_id=sid, lo=1, hi=hi)
    cands: list[Candidate] = []
    for img in data.get("images") or []:
        lic = img.get("license") or {}
        cands.append(Candidate(
            title=str(img.get("title") or ""),
            image_url=str(img.get("image_url") or ""),
            page_url=str(img.get("source_url") or ""),
            source="rescollection",
            width=int(img.get("width") or 0),
            height=int(img.get("height") or 0),
            origin=str(img.get("source") or ""),
            license_spdx=str(lic.get("spdx") or ""),
            license_name=str(lic.get("name") or ""),
            license_url=str(lic.get("url") or ""),
            creator=str(img.get("creator") or ""),
            thumb_url=str(img.get("thumb_url") or ""),
            file_url=str(img.get("file_url") or ""),
            api_index=int(img.get("index") or 0),
        ))
    notes.append(f"  已取回 {len(cands)} 条元数据（索引 1..{hi}）")
    return cands, notes


def provider_names() -> tuple[str, ...]:
    """默认优先级顺序：自建 API → 中文本地网页 → 图库。别在别处另排一份。"""
    return ("rescollection", "360", "bing", "sogou", "pexels", "pixabay")


def providers_available() -> dict[str, bool]:
    return {
        "rescollection": True,
        "360": True,
        "bing": True,
        "sogou": True,
        "pexels": bool(os.environ.get("PEXELS_API_KEY")),
        "pixabay": bool(os.environ.get("PIXABAY_API_KEY")),
    }


def collect(query: str, count: int, sources: list[str] | None) -> tuple[list[Candidate], list[str]]:
    notes: list[str] = []
    enabled = providers_available()
    # 顺序即优先级：自建 API（授权干净）→ 中文本地网页（准但权利不明）→ 图库（需 key）
    wanted = sources or [name for name in provider_names() if enabled[name]]
    candidates: list[Candidate] = []
    for name in wanted:
        if name in ("pexels", "pixabay") and not enabled[name]:
            notes.append(f"{name}：没有 API key，已跳过（可设 {name.upper()}_API_KEY）")
            continue
        try:
            if name == "rescollection":
                got, sub_notes = collect_rescollection(query, count)
                candidates += got
                notes.extend(sub_notes)
            elif name == "360":
                candidates += search_360(query, count)
            elif name == "bing":
                candidates += search_bing(query, count)
            elif name == "sogou":
                candidates += search_sogou(query, count)
            elif name == "pexels":
                candidates += _keyed_provider("pexels", query, count, os.environ["PEXELS_API_KEY"])
            elif name == "pixabay":
                candidates += _keyed_provider("pixabay", query, count, os.environ["PIXABAY_API_KEY"])
            else:
                notes.append(f"未知来源 {name}，跳过")
        except Exception as exc:  # noqa: BLE001 - 单个源失败不影响其它源（兜底是有意的）
            notes.append(f"{name} 检索失败：{exc}")
    return candidates, notes


# ---------------------------------------------------------------- 排名

def rank(candidates: list[Candidate], query: str, count: int,
         require_terms: list[list[str]] | None = None) -> list[Candidate]:
    """打分 → 实体门 → 降权 → 按分排序，返回前 count 条。"""
    scored: list[Candidate] = []
    for cand in candidates:
        cand.score, cand.matched = score_candidate(query, cand)
        if not require_terms_ok(require_terms, cand):
            cand.rejected = "实体门未命中（required_terms 不满足）"
            scored.append(cand)
            continue
        junk = apply_junk_penalty(cand)
        if junk:
            cand.rejected = junk
            scored.append(cand)
            continue
        scored.append(cand)
    clean = [c for c in scored if not c.rejected]
    clean.sort(key=lambda c: c.score, reverse=True)
    return clean[:count]


# ---------------------------------------------------------------- 下载与登记

def fetch_image(url: str, target: Path, referer: str = "", min_bytes: int = 8_000) -> dict:
    payload = _http_get(url, timeout=60, referer=referer or url)
    if len(payload) < min_bytes:
        raise FindError(f"下载内容过小（{len(payload)} 字节，低于 {min_bytes}），大概率不是图片：{url}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(payload)
    info = {"bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
    try:
        from PIL import Image  # noqa: PLC0415

        with Image.open(target) as img:
            info["width"], info["height"] = img.size
            info["format"] = img.format
    except Exception as exc:  # noqa: BLE001
        target.unlink(missing_ok=True)
        raise FindError(f"下载的不是有效图片（{exc}）：{url}") from exc
    return info


def manifest_path(images_dir: Path) -> Path:
    return images_dir / "image_sources.json"


def register(images_dir: Path, entry: dict) -> None:
    path = manifest_path(images_dir)
    data = json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else {"items": []}
    data.setdefault("items", [])
    data["items"] = [i for i in data["items"] if i.get("filename") != entry["filename"]]
    data["items"].append(entry)
    data["generated_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    data["license_verification"] = "provider metadata used; manual review recommended for external delivery"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def make_entry(cand: Candidate, filename: str, slide: str, purpose: str, query: str, info: dict) -> dict:
    """字段与 ppt-master 的 `image_sources.json` 对齐（它只读 license_tier 决定要不要署名）。"""
    tier, why = license_tier_for(cand.license_spdx, cand.license_name)
    if cand.source in ("pexels", "pixabay") and not cand.license_spdx:
        tier, why = "no-attribution", "图库自有许可（免署名）"
    provider = f"rescollection/{cand.origin}" if (cand.source == "rescollection" and cand.origin) else cand.source
    required = tier == "attribution-required"
    risk = license_risk(cand.license_spdx)
    note_bits = [f"相关度={cand.score}"]
    if cand.matched:
        note_bits.append(f"命中词={','.join(cand.matched)}")
    note_bits.append(f"来源={provider}")
    if cand.api_index:
        note_bits.append(f"API索引={cand.api_index}")
    note_bits.append(why)
    if risk:
        note_bits.append(f"使用限制={risk}（公开发布前须人工确认）")
    return {
        "filename": filename,
        "slide": slide,
        "purpose": purpose,
        "search_query": query,
        "orientation": "landscape" if info.get("width", 0) >= info.get("height", 0) else "portrait",
        "provider": provider,
        "title": cand.title,
        "author": cand.creator,
        "source_page_url": cand.page_url or cand.image_url,
        "download_url": info.get("download_url") or cand.file_url or cand.image_url,
        "license_name": cand.license_name or {
            "pexels": "Pexels License", "pixabay": "Pixabay License",
        }.get(cand.source, "unverified — web page"),
        "license_url": cand.license_url,
        "license_tier": tier,
        "attribution_required": required,
        "width": info.get("width", 0),
        "height": info.get("height", 0),
        "attribution_text": attribution_text_for(cand) if required else "",
        "status": "sourced",
        "note": "；".join(note_bits),
        "score": cand.score,
        "matched_terms": cand.matched,
        # 只在有值时写入，避免给网页抓取的条目塞一堆空字段
        **({"license_spdx": cand.license_spdx} if cand.license_spdx else {}),
        **({"license_risk": risk} if risk else {}),
    }


# ---------------------------------------------------------------- 命令

# ---------------------------------------------------------------- 查询体检（治"乱找"）

def lint_query(query: str) -> tuple[list[str], list[str]]:
    """诊断查询词，返回 (问题, 建议)。规则全部可解释，不做"智能改写"。"""
    problems: list[str] = []
    advice: list[str] = []
    q = (query or "").strip()
    if not q:
        return ["查询是空的"], ["写一个看得见的主体，例如「loess plateau cave dwelling」"]
    toks = tokenize(q)
    if len(toks) <= 1:
        problems.append(f"只有 {len(toks)} 个词元，太笼统")
        advice.append("加一个限定：地点 / 年代 / 动作 / 视角，例如「classroom students rural china」")
    vague = [w for w in VAGUE_WORDS if w and w in q.lower()]
    if vague:
        problems.append("含抽象词：" + "、".join(vague[:6]))
        advice.append("抽象词在图库里没有对应画面，换成它的具象载体（「坚持」→ 老人手写笔记 / 长跑的脚）")
    if not re.search(r"[a-zA-Z]{3,}", q):
        advice.append("纯中文：本 API 主力源是 Wikimedia/Cleveland/Wellcome，中文命中率明显低，"
                      "补一条英文查询（同一主体）")
    if len(q) > 60:
        problems.append(f"查询长 {len(q)} 字符，通常只会召回噪声")
        advice.append("拆成 2~3 条独立查询各自 shortlist，再挑")
    if re.search(r"(省|市|县|区|镇|乡|校|局|厅|委|大学|中学|小学)", q):
        advice.append("含行政区划/机构名：这类图多半没有公开实拍，先 extract 抽材料图，再用网页兜底")
    return problems, advice


def cmd_lint_query(args: argparse.Namespace) -> int:
    toks = tokenize(args.query)
    problems, advice = lint_query(args.query)
    print(f"查询：{args.query}")
    print(f"  词元 {len(toks)} 个：{' / '.join(toks)}")
    if not problems:
        print("  ✓ 没有硬问题")
    for p in problems:
        print(f"  ✗ {p}")
    for a in advice:
        print(f"  · {a}")
    print("\n按页面角色的查询模板（同一张表也写在 SKILL.md）：")
    for role, hint in ROLE_QUERY_HINTS.items():
        print(f"  {role:<8} {hint}")
    return 2 if (args.strict and problems) else 0


# ---------------------------------------------------------------- 联系表（视觉筛选）

def _font(size: int):
    from PIL import ImageFont  # noqa: PLC0415

    for path in (str(_sys_dir("Fonts") / "msyh.ttc"), str(_sys_dir("Fonts") / "simhei.ttf"),
                 str(_sys_dir("Fonts") / "arial.ttf"),
                 "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"):
        try:
            return ImageFont.truetype(path, size)
        except Exception:  # noqa: BLE001 - 字体缺失就用默认
            continue
    return ImageFont.load_default()


def _ellipsis(draw, text: str, font, max_w: float) -> str:
    if not text:
        return ""
    if draw.textlength(text, font=font) <= max_w:
        return text
    while text and draw.textlength(text + "…", font=font) > max_w:
        text = text[:-1]
    return text + "…"


def build_contact_sheet(items: list[dict], sheet_path: Path, query: str,
                        tile_w: int = 420, tile_h: int = 340) -> dict:
    """把候选缩略图拼成一张**编号联系表**：模型只看一张图就能逐格判定。"""
    from PIL import Image, ImageDraw  # noqa: PLC0415

    pad, header_h = 12, 58
    n = max(1, len(items))
    cols = 3 if n > 4 else (2 if n > 1 else 1)
    rows = (n + cols - 1) // cols
    width = pad * 2 + cols * tile_w
    height = header_h + pad + rows * tile_h
    sheet = Image.new("RGB", (width, height), "#ffffff")
    draw = ImageDraw.Draw(sheet)

    f_title, f_sub, f_cap, f_num = _font(20), _font(13), _font(13), _font(22)
    draw.text((pad, 10), _ellipsis(draw, f"候选联系表 · {query}", f_title, width - pad * 2), fill="#0f172a", font=f_title)
    draw.text((pad, 34), f"共 {n} 张　编号即 pick --index　·　先看图判定，再下载原图",
              fill="#5b6b82", font=f_sub)

    drawn = 0
    for pos, it in enumerate(items):
        col, row = pos % cols, pos // cols
        x0 = pad + col * tile_w
        y0 = header_h + row * tile_h
        draw.rectangle([x0 + 4, y0 + 4, x0 + tile_w - 4, y0 + tile_h - 8], outline="#dbe4f0", width=2)

        img_area = (tile_w - 28, tile_h - 100)
        thumb = it.get("_thumb_path")
        box_x, box_y = x0 + 14, y0 + 14
        if thumb and Path(thumb).is_file():
            try:
                with Image.open(thumb) as im:
                    im = im.convert("RGB")
                    im.thumbnail(img_area, Image.LANCZOS)
                    sheet.paste(im, (box_x + (img_area[0] - im.width) // 2,
                                     box_y + (img_area[1] - im.height) // 2))
            except Exception as exc:  # noqa: BLE001
                draw.text((box_x, box_y + 6), f"缩略图损坏：{exc}"[:40], fill="#b42318", font=f_sub)
        else:
            draw.rectangle([box_x, box_y, box_x + img_area[0], box_y + img_area[1]], fill="#f5f8fd")
            draw.text((box_x + 10, box_y + img_area[1] // 2), "缩略图未取到", fill="#b42318", font=f_sub)

        # 编号块：与 shortlist.json 的 index 严格一致
        label = str(it.get("index") or pos + 1)
        chip_w = 34 if len(label) < 3 else 46
        draw.rectangle([box_x, box_y, box_x + chip_w, box_y + 30], fill="#2563eb")
        draw.text((box_x + 9, box_y + 4), label, fill="#ffffff", font=f_num)

        cap_y = y0 + tile_h - 76
        title = _ellipsis(draw, it.get("title") or "(无标题)", f_cap, tile_w - 30)
        draw.text((x0 + 14, cap_y), title, fill="#0f172a", font=f_cap)
        w, h = it.get("width") or 0, it.get("height") or 0
        size = f"{w}x{h}" if w and h else "尺寸未知"
        lic = it.get("license_spdx") or "无授权信息"
        meta = f"{it.get('source') or '?'} · {size} · {lic}"
        draw.text((x0 + 14, cap_y + 19), _ellipsis(draw, meta, f_sub, tile_w - 30),
                  fill="#5b6b82", font=f_sub)
        warn = it.get("_warn")
        if warn:
            draw.text((x0 + 14, cap_y + 38), _ellipsis(draw, warn, f_sub, tile_w - 30),
                      fill="#b45309", font=f_sub)
        drawn += 1

    sheet_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(sheet_path, "JPEG", quality=88)
    return {"sheet": str(sheet_path), "cols": cols, "rows": rows,
            "width": width, "height": height, "tiles": drawn}


def cmd_shortlist(args: argparse.Namespace) -> int:
    """搜 → 抓缩略图 → 拼编号联系表 → 写 shortlist.json。**不下载原图**。"""
    problems, advice = lint_query(args.query)
    for p in problems:
        print(f"  ✗ 查询体检：{p}")
    for a in advice:
        print(f"  · {a}")
    if problems:
        print("  （仍要搜就继续；搜索结果不理想时按上面改查询）\n")

    client = ResCollection()
    limit = int(args.limit or max(args.count, 12))
    first = client.search(args.query, limit=limit, sources=args.sources)
    total = int(first.get("count") or 0)
    sid = str(first.get("search_id") or "")
    if total <= 0 or not sid:
        print(f"没有搜到「{args.query}」：换更具体的关键词，或去掉 --sources 限制", file=sys.stderr)
        return 2
    hi = max(1, min(total, args.count))
    data = client.fetch(sid, 1, hi)

    items: list[dict] = []
    for img in data.get("images") or []:
        lic = img.get("license") or {}
        items.append({
            "index": int(img.get("index") or 0),
            "title": img.get("title") or "",
            "source": img.get("source") or "",
            "width": int(img.get("width") or 0),
            "height": int(img.get("height") or 0),
            "license_spdx": lic.get("spdx") or "",
            "license_name": lic.get("name") or "",
            "license_url": lic.get("url") or "",
            "creator": img.get("creator") or "",
            "thumb_url": img.get("thumb_url") or "",
            "file_url": img.get("file_url") or "",
            "image_url": img.get("image_url") or "",
            "source_url": img.get("source_url") or "",
        })
    if not items:
        print("API 返回了 0 张图，没有可看的候选", file=sys.stderr)
        return 2

    slug = args.slide or (re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "_", args.query).strip("_")[:24] or "query")
    outdir = Path(args.output) / "_shortlist" / slug
    thumbs = outdir / "thumbs"
    thumbs.mkdir(parents=True, exist_ok=True)

    failed: list[str] = []
    for it in items:
        n = it["index"]
        if not it["thumb_url"]:
            failed.append(f"#{n} 没有 thumb_url")
            continue
        target = thumbs / f"{n:02d}.jpg"
        try:
            fetch_image(it["thumb_url"], target, min_bytes=1_500)
            it["_thumb_path"] = str(target)
        except FindError as exc:
            failed.append(f"#{n} {exc}")

    # 0) 相关度：API 是按图源分组返回的，不按相关性排序；把明显跑偏的标出来，
    #    否则"loess plateau"会把哈士奇狗排在中间，看着像是搜错了。
    for it in items:
        probe = Candidate(title=it.get("title") or "", image_url=it.get("image_url") or "",
                          page_url=it.get("source_url") or "", source=it.get("source") or "")
        score, matched = score_candidate(args.query, probe)
        it["score"] = score
        it["matched_terms"] = matched
        if score < SCORE_THRESHOLD:
            it["_warn"] = f"相关度 {score:.2f} 偏低（标题未命中查询，多半主题外）"

    # 1) 同源去重：同一文件被两个图源收录（或同标题同尺寸的两个副本）。
    #    只用**确定性**判据（页面地址/图源+标题），"同一处风景不同机位"留给视觉模型判断——
    #    灰度指纹在实测里两头都不准（该抓的没抓、还把彩色与黑白的同一构图当成重复）。
    seen_key: dict[str, int] = {}
    for it in items:
        keys = []
        src = (it.get("source_url") or "").strip().lower()
        if src:
            keys.append(src)
        else:
            title = re.sub(r"\s+", " ", (it.get("title") or "")).strip().lower()
            if title:
                keys.append(f"{it.get('source') or ''}|{title}")
        hit = next((seen_key[k] for k in keys if k in seen_key), None)
        if hit is not None:
            it["dup_of"] = hit
            it["_warn"] = (it["_warn"] + "；" if it.get("_warn") else "") + \
                f"= 与 #{hit} 指向同一张图（同源/同标题）"
        for k in keys:
            seen_key.setdefault(k, it["index"])

    # 2) 尺寸提示：封面/章节页要满版，小图必然糊
    if args.role in ("cover", "section"):
        for it in items:
            w = int(it.get("width") or 0)
            hint = ""
            if w and w < 1600:
                hint = f"仅 {w}px 宽，满版会糊"
                it["size_hint"] = "small"
            elif not w:
                hint = "尺寸未知，下载后才知"
                it["size_hint"] = "unknown"
            if hint:
                it["_warn"] = (it["_warn"] + "；" if it.get("_warn") else "") + hint

    sheet = build_contact_sheet(items, outdir / "sheet.jpg", args.query)
    record = {
        "query": args.query,
        "slide": args.slide,
        "purpose": args.purpose,
        "role": args.role,
        "search_id": sid,
        "api_base": client.base,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "expire_in": int(first.get("expire_in") or RC_SESSION_TTL),
        "count_total": total,
        "returned": len(items),
        **sheet,
        "items": [{k: v for k, v in it.items() if not k.startswith("_")} for it in items],
    }
    (outdir / "shortlist.json").write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n",
                                           encoding="utf-8")

    print(f"\n✓ 共 {total} 张，取回前 {len(items)} 张；联系表：{sheet['sheet']}")
    print(f"  清单：{outdir / 'shortlist.json'}")
    for it in items:
        w, h = it["width"], it["height"]
        size = f"{w}x{h}" if w and h else "尺寸未知"
        dup = f"  =#{it['dup_of']}" if it.get("dup_of") else ""
        size_hint = "  ⚠小图" if it.get("size_hint") == "small" else ""
        low = "  ⚠低相关" if float(it.get("score") or 0) < SCORE_THRESHOLD else ""
        print(f"  {it['index']:>2}. [{it['source']}] {it['title'][:40]:<42} {size:<11} "
              f"{it['license_spdx'] or '-':<12} 相关={float(it.get('score') or 0):.2f}"
              f"{dup}{size_hint}{low}")
    if failed:
        print(f"\n  ⚠ {len(failed)} 张缩略图没取到（联系表上会显示为空白）：")
        for msg in failed[:5]:
            print(f"    · {msg}")
    print("\n下一步：")
    print("  1) 用**看图能力**读上面这张联系表，按 ppt-image-sourcing §2.5 的六条判据逐格判定"
          "（主体是否对、是否为示意图、有无水印文字、构图能否放字）")
    print("  2) 选中后按编号下载原图：")
    print(f'     python imagefind.py pick --from-shortlist "{outdir / "shortlist.json"}" \\')
    print(f'         --index <编号> --name {args.slide or "NN"}_cover.jpg --slide {args.slide or "NN"} '
          f'-o {args.output}')
    print(f"  ⚠ search_id {RC_SESSION_TTL // 60} 分钟过期；过期后原图地址会报 1006，重跑 shortlist 即可")
    return 0


def _pick_from_shortlist(args: argparse.Namespace) -> int:
    """按 shortlist 的编号下载原图 —— 编号即索引，不会与联系表错位。"""
    path = Path(args.from_shortlist)
    if not path.is_file():
        print(f"找不到 shortlist.json：{path}", file=sys.stderr)
        return 2
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    items = data.get("items") or []
    hit = next((it for it in items if int(it.get("index") or 0) == int(args.index)), None)
    if hit is None:
        print(f"编号 {args.index} 不在候选里（可选：{', '.join(str(i.get('index')) for i in items)}）",
              file=sys.stderr)
        return 2

    cand = Candidate(
        title=hit.get("title") or "",
        image_url=hit.get("image_url") or "",
        page_url=hit.get("source_url") or "",
        source="rescollection",
        width=int(hit.get("width") or 0),
        height=int(hit.get("height") or 0),
        origin=hit.get("source") or "",
        license_spdx=hit.get("license_spdx") or "",
        license_name=hit.get("license_name") or "",
        license_url=hit.get("license_url") or "",
        creator=hit.get("creator") or "",
        thumb_url=hit.get("thumb_url") or "",
        file_url=hit.get("file_url") or "",
        api_index=int(hit.get("index") or 0),
    )
    query = args.query or data.get("query") or ""
    cand.score, cand.matched = score_candidate(query, cand)

    images_dir = Path(args.output)
    target = images_dir / args.name
    errors: list[str] = []
    info: dict | None = None
    for url in (cand.file_url, cand.image_url, cand.thumb_url):
        if not url:
            continue
        try:
            info = fetch_image(url, target, min_bytes=4_000)
            info["download_url"] = url
            break
        except FindError as exc:
            errors.append(str(exc))
    if info is None:
        print("三档地址都下载失败（联系表可能已过期，重跑 shortlist 生成新的）：", file=sys.stderr)
        for e in errors:
            print(f"  ✗ {e}", file=sys.stderr)
        return 2

    if info.get("width", 0) < args.min_width or info.get("height", 0) < args.min_height:
        target.unlink(missing_ok=True)
        print(f"✗ {info.get('width')}x{info.get('height')} 小于要求 {args.min_width}x{args.min_height}："
              f"投影会糊，换一张（或显式降低 --min-width）", file=sys.stderr)
        return 2

    if info["download_url"] == cand.thumb_url:
        print("  ⚠ 只取到 480px 缩略图（原图地址不可用）：满版图/封面会糊，建议换一张")

    from_thumb_only = info["download_url"] == cand.thumb_url
    entry = make_entry(cand, args.name, args.slide, args.purpose, query, info)
    if from_thumb_only:
        entry["note"] += "；⚠ 仅缩略图"
    register(images_dir, entry)

    tier = entry["license_tier"]
    print(f"✓ 已下载 {args.name}  #{args.index}  {info['width']}x{info['height']}  "
          f"{info['bytes'] / 1024:.0f} KB  相关度={cand.score}")
    print(f"  授权：{entry['license_name']} → license_tier={tier}")
    if entry["attribution_required"]:
        print(f"  ⚠ 需署名，请把这句放进页面：{entry['attribution_text']}")
    risk = entry.get("license_risk")
    if risk:
        print(f"  ⚠ 使用限制：{risk} —— 公开发布前必须人工确认（校内使用可先继续）")
    print(f"  出处：{cand.page_url or '(无)'}")
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    candidates, notes = collect(args.query, args.count, args.source)
    for note in notes:
        print(f"  · {note}")
    ranked = rank(candidates, args.query, args.count, _groups(args.require_terms))
    if not candidates:
        print("检索返回 0 条候选：检查网络，或换一个更常见的查询词", file=sys.stderr)
        return 2
    if not ranked:
        print(f"检索到 {len(candidates)} 条，但全部被实体门或降权词淘汰（没下载任何东西）", file=sys.stderr)
        return 2
    passed = [c for c in ranked if c.score >= args.threshold]
    for i, cand in enumerate(ranked, 1):
        flag = "✓" if cand.score >= args.threshold else "✗"
        print(f"{i:>2}. {flag} score={cand.score:.2f} [{cand.source}] {cand.title[:46]}")
        print(f"    {cand.image_url[:110]}")
        if cand.matched:
            print(f"    命中：{','.join(cand.matched)}")
    print(f"\n候选 {len(candidates)} 条；达标 {len(passed)} 条；不达标 {len(ranked) - len(passed)} 条"
          f"；被门淘汰 {len(candidates) - len(ranked)} 条（阈值 {args.threshold}）")
    if not passed:
        print("⚠ 没有一条达标：这类题材多半被 SEO 垃圾占了，建议换源（pexels/pixabay）或"
              "改用「材料抽图」——python imagefind.py extract <你的docx/pptx>")
    return 0


def _groups(raw: list[str] | None) -> list[list[str]] | None:
    if not raw:
        return None
    groups = []
    for item in raw:
        aliases = [a.strip() for a in item.split("|") if a.strip()]
        if aliases:
            groups.append(aliases)
    return groups or None


def cmd_pick(args: argparse.Namespace) -> int:
    if getattr(args, "from_shortlist", None):
        return _pick_from_shortlist(args)
    if not args.query:
        print("pick 需要查询词，或用 --from-shortlist <shortlist.json> --index N 按编号取图",
              file=sys.stderr)
        return 1
    candidates, notes = collect(args.query, max(args.count, 8), args.source)
    for note in notes:
        print(f"  · {note}")
    ranked = rank(candidates, args.query, args.count, _groups(args.require_terms))
    if not ranked:
        print("没有合格候选，未下载任何文件", file=sys.stderr)
        return 2
    images_dir = Path(args.output)
    last_error = ""
    for cand in ranked:
        if cand.score < args.threshold:
            last_error = last_error or f"分数 {cand.score:.2f} 低于阈值 {args.threshold}"
            continue
        target = images_dir / args.name
        try:
            info = fetch_image(cand.image_url, target, referer=cand.page_url)
        except FindError as exc:
            last_error = str(exc)
            continue
        if info.get("width", 0) < args.min_width or info.get("height", 0) < args.min_height:
            target.unlink(missing_ok=True)
            last_error = (f"{info.get('width')}x{info.get('height')} 小于要求的 "
                          f"{args.min_width}x{args.min_height}")
            print(f"  · 跳过 {cand.score:.2f} 的候选：{last_error}")
            continue
        register(images_dir, make_entry(cand, args.name, args.slide, args.purpose, args.query, info))
        print(f"✓ 已下载 {args.name}  {info['width']}x{info['height']}  "
              f"{info['bytes'] / 1024:.0f} KB  相关度={cand.score}")
        print(f"  来源：{cand.source}  出处：{cand.page_url or '(无)'}")
        if cand.matched:
            print(f"  依据：命中「{','.join(cand.matched)}」")
        return 0
    print(f"全部候选下载失败或达标失败：{last_error}", file=sys.stderr)
    return 2


def _parse_pages(chunks: list[str] | None) -> set[int]:
    """把 "1,3-5,9" 解析成页码集合（逗号与区间都吃）。"""
    pages: set[int] = set()
    for chunk in chunks or []:
        for part in str(chunk).split(","):
            part = part.strip()
            if not part:
                continue
            if "-" in part:
                lo, hi = part.split("-", 1)
                pages.update(range(int(lo), int(hi) + 1))
            else:
                pages.add(int(part))
    return pages


def _pages_with_roles(path: Path) -> dict[str, str]:
    """从内容蓝图读 {页码: role} —— role 是"哪页是封面/章节页"的唯一真源。"""
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    slides = data.get("slides") or data.get("pages") or []
    out: dict[str, str] = {}
    for item in slides:
        no = str(item.get("no") or item.get("slide") or "").strip()
        role = str(item.get("role") or "").strip().lower()
        if no:
            out[no] = role
    return out


def cmd_plan(args: argparse.Namespace) -> int:
    """写配图计划。

    2026-11-25 修：以前 needs_image 完全由 agent 手填，**少声明 = 没有要求** ——
    实测一本 20 页稿子只声明 3 页要图，`check` 照样 exit 0，封面与四个章节页全是纯文字。
    现在：给了 --blueprint 就按 role 自动置 true；只有显式 --exempt 才能改回 false，
    且必须写 --exempt-reason（理由落进计划文件，供 flowcheck 与交付说明引用）。
    """
    need_pages = _parse_pages(args.need)
    roles: dict[str, str] = {}
    auto: set[int] = set()
    if args.blueprint:
        roles = _pages_with_roles(Path(args.blueprint))
        if not roles:
            raise FindError("蓝图里读不到 role：先给每页写 role（cover/section/content/ending）再生成配图计划")
        for no, role in roles.items():
            if role in IMAGE_REQUIRED_ROLES and no.isdigit():
                auto.add(int(no))
        need_pages |= auto
    exempt = _parse_pages(args.exempt)
    if exempt and not (args.exempt_reason or "").strip():
        raise FindError("--exempt 必须同时给 --exempt-reason：写清为什么这几页不需要图")

    items = []
    for page in range(1, args.pages + 1):
        slide = f"{page:02d}"
        item = {
            "slide": slide,
            "role": roles.get(slide, ""),
            "needs_image": page in need_pages and page not in exempt,
            "purpose": "",
            "query": "",
        }
        if page in exempt:
            item["exempt_reason"] = args.exempt_reason.strip()
        items.append(item)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    plan: dict = {"items": items}
    if roles:
        plan["source_blueprint"] = str(args.blueprint)
        plan["auto_required_roles"] = sorted(IMAGE_REQUIRED_ROLES)
    out.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"已写 {out}：共 {args.pages} 页，需配图 {len(need_pages - exempt)} 页")
    if auto:
        print("  按蓝图 role 自动置「需配图」：" + "、".join(f"P{n:02d}" for n in sorted(auto)))
    if not args.blueprint:
        print("  ⚠ 没给 --blueprint：封面/章节页不会自动置位，最容易漏图的就是这两类"
              "（flowcheck 材料关会拦，但早发现更省事）")
    if exempt:
        print(f"  豁免 {len(exempt)} 页：{args.exempt_reason.strip()}")
    return 0


def cmd_necessity(args: argparse.Namespace) -> int:
    """判每一页"需不需要图"，把依据写进 image_plan.json，供 check 机检。

    为什么要有这一步：以前只有 A4（封面/章节/结尾必须有图）一条底线，
    **内容页配不配图完全靠 agent 自觉** —— 结果就是「能不配就不配」（29 页 3 张图），
    或者走到另一头「抓到就往里塞」。标杆实测：22 页里真正配内容图的只有 9 页（41%），
    其余 13 页一张内容照片都没有。所以既要拦"该配没配"，也要拦"不该配硬配"。
    """
    blueprint = Path(args.blueprint)
    if not blueprint.is_file():
        raise FindError(f"找不到内容蓝图：{blueprint}")
    data = json.loads(blueprint.read_text(encoding="utf-8-sig"))
    slides = data.get("slides") or data.get("pages") or []
    if not slides:
        raise FindError("蓝图里没有 slides：先写内容蓝图（每页要有 no / title / bullets / role）")

    verdicts: dict[str, dict] = {}
    for slide in slides:
        no = str(slide.get("no") or slide.get("slide") or "").strip()
        if not no:
            continue
        verdicts[no] = judge_necessity(str(slide.get("title") or ""),
                                       slide.get("bullets") or [],
                                       str(slide.get("role") or "").strip().lower())

    print(f"{'页':<5}{'判定':<12}{'要图':<5}依据")
    for no, v in sorted(verdicts.items()):
        label = {"atmosphere": "氛围·满版", "": "需表态"}.get(v["kind"], v["kind"])
        flag = "必须" if v["kind"] == "atmosphere" else "待定"
        print(f"{no:<5}{label:<12}{flag:<5}{v['reason']}")
        for hint in v.get("hints") or []:
            print(f"{'':<5}{'':<12}{'':<5}  ↳ {hint}")
    atmo = sum(1 for v in verdicts.values() if v["kind"] == "atmosphere")
    print(f"\n共 {len(verdicts)} 页：氛围页 {atmo}（机器判定，必须有满版图）/ "
          f"内容页 {len(verdicts) - atmo}（需逐页表态）")
    print("  标杆参考：22 页里真正配内容图 9 页（41%），其中满版 5 页（23%）；"
          "其余 13 页一张内容照片都没有 —— 所以'多配图'不等于好")
    print("  表态方式：image_plan.json 里写 necessity=visual（靠看见，配图）或 idea（靠想通，用图形）"
          "+ necessity_reason（一句依据）")

    mismatches: list[tuple[str, str, str]] = []
    if args.plan:
        plan_path = Path(args.plan)
        plan = (json.loads(plan_path.read_text(encoding="utf-8-sig"))
                if plan_path.is_file() else {"items": []})
        by_slide = {str(i.get("slide")): i for i in plan.get("items", [])}
        for no, v in verdicts.items():
            item = by_slide.get(no)
            if item is None:
                item = {"slide": no, "purpose": "", "query": "", "needs_image": False}
                plan.setdefault("items", []).append(item)
                by_slide[no] = item
            # 建议一律落盘，但**只有"氛围页"直接当判据**：
            # 氛围页（封面/章节/结尾）词表 5/5 精确命中；内容页词表精确率仅 29%，
            # 只作建议 —— 真判据要求 agent 逐页表态（necessity + necessity_reason）。
            item["necessity_advice"] = v["kind"]
            item["necessity_advice_reason"] = v["reason"]
            item["necessity_matched"] = v["matched"]
            item["suggest_image"] = v["needs_image"]
            if args.write_plan and v["kind"] == "atmosphere":
                exempt = str(item.get("exempt_reason") or "").strip()
                item["necessity"] = "atmosphere"
                item["necessity_reason"] = v["reason"]
                if not exempt:
                    item["needs_image"] = True
        if args.write_plan:
            plan["items"].sort(key=lambda i: str(i.get("slide")))
            plan["necessity_source"] = str(blueprint)
            plan["necessity_note"] = ("necessity 由 agent 逐页表态；necessity_advice 只是词表建议"
                                      "（氛围页 5/5 可信，内容页精确率约 29%，不作判据）")
            plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n",
                                 encoding="utf-8")
            print(f"\n已写进 {plan_path}：氛围页直接置 needs_image；其余只记 suggest_image 供你参考")
        undeclared: list[str] = []
        for no, v in verdicts.items():
            item = by_slide.get(no) or {}
            exempt = str(item.get("exempt_reason") or "").strip()
            if v["kind"] == "atmosphere":
                if not item.get("needs_image") and not exempt:
                    mismatches.append((no, "该配没配（硬判据）", v["reason"]))
                continue
            decl = str(item.get("necessity") or "").strip()
            if decl not in ("visual", "idea"):
                undeclared.append(no)
            elif decl == "visual" and not item.get("needs_image") and not exempt:
                mismatches.append((no, "声明'该配图'却没置 needs_image（自相矛盾）",
                                   str(item.get("necessity_reason") or "")))
            elif decl == "idea" and item.get("needs_image") and not exempt:
                mismatches.append((no, "声明'不配照片'却置了 needs_image（确认不是为配而配）",
                                   str(item.get("necessity_reason") or "")))
        if undeclared:
            shown = "、".join(undeclared[:12]) + ("…" if len(undeclared) > 12 else "")
            print(f"\n还有 {len(undeclared)} 页没表态：{shown}")
        if mismatches:
            hard = [x for x in mismatches if "硬判据" in x[1]]
            print(f"\n与 image_plan.json 不一致 {len(mismatches)} 处（其中硬判据 {len(hard)} 处）：")
            for no, kind, why in mismatches:
                print(f"  {'✗' if '硬判据' in kind or '自相矛盾' in kind else '·'} 第 {no} 页 {kind}：{why}")
        elif not undeclared:
            print("\n✓ 与 image_plan.json 一致")
    hard_any = any(("硬判据" in m[1]) or ("自相矛盾" in m[1]) for m in mismatches)
    return 2 if (hard_any and args.strict) else 0


def cmd_check(args: argparse.Namespace) -> int:
    """门禁：该有图没图 = error；图与页主题对不上 = error；授权字段缺失 = error。"""
    plan_path, images_dir = Path(args.plan), Path(args.images)
    if not plan_path.is_file():
        raise FindError(f"找不到配图计划：{plan_path}")
    plan = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    sources_path = manifest_path(images_dir)
    sources = json.loads(sources_path.read_text(encoding="utf-8-sig")) if sources_path.is_file() else {"items": []}
    by_slide: dict[str, list[dict]] = {}
    for item in sources.get("items", []):
        by_slide.setdefault(str(item.get("slide") or ""), []).append(item)

    errors: list[str] = []
    warnings: list[str] = []
    used_files: dict[str, list[str]] = {}
    # ---- 配方门禁（imageplan.py 生成的 recipe）-------
    recipe_pages, recipe_ok_pages = 0, 0
    for item in plan.get("items", []):
        recipe = str(item.get("recipe") or "").strip()
        if not recipe:
            continue
        slide = f"{item.get('slide')}"
        entries = by_slide.get(slide, [])
        photos = [e for e in entries
                  if not str(e.get("provider") or "").lower().startswith(("icon", "graphic"))]
        graphics = [e for e in entries if e not in photos]
        got = len(photos) + len(graphics)
        want = int(item.get("image_slots") or 0)
        if recipe == "point_cards":
            recipe_pages += 1
            need = -(-2 * want // 3)
            if got >= need:
                recipe_ok_pages += 1
            else:
                errors.append(
                    f"第 {slide} 页是「点卡片」配方，{want} 个点位只落实 {got} 个"
                    f"（至少要 {need} 个，即 2/3）：每个点要么配小图，要么配图标"
                    f"（图标条目 provider 写 icon/…，只算画面不算照片）")
        elif recipe in ("split_side", "background_full"):
            recipe_pages += 1
            if got >= 1:
                recipe_ok_pages += 1
            else:
                errors.append(f"第 {slide} 页配方是「{recipe}」，但一张图都没落实")
        elif recipe == "no_photo":
            recipe_pages += 1
            recipe_ok_pages += 1

    # R1 使用率：内容页配图率
    content_items = [i for i in plan.get("items", [])
                     if str(i.get("recipe") or "") and str(i.get("recipe")) != "background_full"]
    if content_items:
        with_img = 0
        for i in content_items:
            ents = by_slide.get(str(i.get("slide")), [])
            if ents:
                with_img += 1
        rate = with_img / len(content_items)
        if rate < 0.30:
            warnings.append(f"内容页配图率 {rate:.0%} 偏低（<30%）：会给人「光文字」的感觉，"
                            f"对照 image_plan 的配方把该配的补上")
        elif rate > 0.65:
            warnings.append(f"内容页配图率 {rate:.0%} 偏高（>65%）：确认不是「为配而配」")

    for item in plan.get("items", []):
        slide = f"{item.get('slide')}"
        entries = by_slide.get(slide, [])
        # 必要性判据：氛围页机器硬判（标杆 5/5 精确）；内容页要求 agent 表态，两个方向都拦。
        # 只有跑过 necessity（计划里有 necessity_source）才强制逐页表态 —— 否则老工程会集体红。
        kind = str(item.get("necessity") or "").strip()
        exempt = str(item.get("exempt_reason") or "").strip()
        adopted = bool(plan.get("necessity_source"))
        if adopted and kind not in ("visual", "idea", "atmosphere") and not exempt:
            errors.append(f"第 {slide} 页没表态（IMAGE-N0）：写 necessity=visual（靠看见，配图）"
                          f"或 idea（靠想通，用图形）+ necessity_reason 一句依据")
        if kind in ("visual", "atmosphere") and not item.get("needs_image") and not exempt:
            errors.append(f"第 {slide} 页判定「需配图」却没声明要图（IMAGE-N1）："
                          f"{item.get('necessity_reason') or '无依据句'}")
        if kind == "idea" and item.get("needs_image") and not exempt:
            warnings.append(f"第 {slide} 页判定「不配照片」却声明要图（IMAGE-N2）："
                            f"{item.get('necessity_reason') or ''} —— 确认不是「为配而配」")
        if item.get("needs_image") and not entries:
            errors.append(f"第 {slide} 页声明必须有图，但 image_sources.json 里没有该页记录（missing_image）")
            continue
        for entry in entries:
            filename = entry.get("filename") or ""
            file_path = images_dir / filename
            if not filename or not file_path.is_file():
                errors.append(f"第 {slide} 页的图 {filename or '(空文件名)'} 在 images/ 里不存在")
                continue
            if not entry.get("license_name") or not entry.get("license_tier"):
                errors.append(f"第 {slide} 页的 {filename} 缺授权字段（license_name / license_tier）")
            if str(entry.get("provider") or "").startswith("rescollection") and entry.get("license_tier") == "manual":
                warnings.append(f"第 {slide} 页的 {filename} 走的是授权干净的 API，tier 却落了 manual："
                                f"确认 license_spdx 有没有写进清单")
            if entry.get("attribution_required") and not entry.get("attribution_text"):
                errors.append(f"第 {slide} 页的 {filename} 需要署名但 attribution_text 为空")
            query = entry.get("search_query") or item.get("query") or ""
            if query:
                score = float(entry.get("score") or 0)
                if not score:
                    cand = Candidate(title=entry.get("title", ""), image_url=entry.get("download_url", ""),
                                     page_url=entry.get("source_page_url", ""))
                    score, _ = score_candidate(query, cand)
                if score < args.threshold:
                    errors.append(
                        f"第 {slide} 页的 {filename} 与查询「{query}」相关度 {score:.2f} < {args.threshold}"
                        f"（image_topic_mismatch）")
            width = int(entry.get("width") or 0)
            if width and width < 1200:
                warnings.append(f"第 {slide} 页的 {filename} 只有 {width}px 宽：投影/打印会糊，"
                                f"封面与满版图建议 >=1600px")
            used_files.setdefault(filename, []).append(slide)
    for filename, slides in used_files.items():
        if len(slides) > 2:
            warnings.append(f"{filename} 在 {len(slides)} 页重复使用（{','.join(slides)}）：确认每页都有新的讲解任务")

    for w in warnings:
        print(f"  · 提示：{w}")
    if errors:
        print("配图门禁未通过：")
        for e in errors:
            print(f"  ✗ {e}")
        return 2
    needed = sum(1 for i in plan.get("items", []) if i.get("needs_image"))
    print(f"配图门禁通过：{needed} 页要求配图，全部有图且相关度与授权字段合格")
    return 0


def cmd_extract(args: argparse.Namespace) -> int:
    """从用户材料（pptx/docx/xlsx）里抽图。

    为什么值得单列一条：本地题材（某县某校某会议）在公开图库里几乎没有对的图，
    而用户提供的材料里往往**本来就有**现场照片——又准又不用担授权。
    """
    import zipfile  # noqa: PLC0415

    source = Path(args.source)
    if not source.is_file():
        raise FindError(f"文件不存在：{source}")
    suffix = source.suffix.lower()
    if suffix not in {".pptx", ".ppsx", ".docx", ".xlsx"}:
        raise FindError(f"只支持 pptx/ppsx/docx/xlsx；{suffix} 请先转成这些格式（PDF 抽图需 PyMuPDF，本机未装）")

    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    image_ext = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff"}
    saved = 0
    skipped = 0
    with zipfile.ZipFile(source) as archive:
        for name in archive.namelist():
            if not re.search(r"/(media|embeddings)/", name):
                continue
            if Path(name).suffix.lower() not in image_ext:
                skipped += 1
                continue
            data = archive.read(name)
            if len(data) < args.min_bytes:
                skipped += 1
                continue
            stem = re.sub(r"[^0-9A-Za-z_\-]+", "", Path(name).stem) or "img"
            target = out_dir / f"mat_{stem}{Path(name).suffix.lower()}"
            target.write_bytes(data)
            try:
                from PIL import Image  # noqa: PLC0415

                with Image.open(target) as img:
                    width, height = img.size
                    fmt = img.format
            except Exception:  # noqa: BLE001 - emf/wmf 之类打不开
                target.unlink(missing_ok=True)
                skipped += 1
                continue
            if min(width, height) < args.min_side:
                target.unlink(missing_ok=True)
                skipped += 1
                continue
            register(out_dir, {
                "filename": target.name,
                "slide": "",
                "purpose": "",
                "search_query": "",
                "orientation": "landscape" if width >= height else "portrait",
                "provider": "user-material",
                "title": f"来自 {source.name} 的 {name}",
                "author": "",
                "source_page_url": "",
                "download_url": "",
                "license_name": "user-provided material",
                "license_url": "",
                "license_tier": "manual",
                "attribution_required": False,
                "width": width,
                "height": height,
                "attribution_text": "",
                "status": "sourced",
                "note": f"材料抽图：{source.name} 内 {name}（{fmt}）",
                "score": 1.0,
                "matched_terms": [],
            })
            saved += 1
            print(f"  ✓ {target.name}  {width}x{height}  {len(data) / 1024:.0f} KB")
    print(f"从 {source.name} 抽出 {saved} 张（跳过 {skipped} 个：过小/非位图/低于 {args.min_side}px）")
    if saved == 0:
        print("没抽到可用位图：可能是矢量图（emf/wmf）或全文字稿", file=sys.stderr)
        return 2
    print(f"清单已写入 {manifest_path(out_dir)}")
    return 0


def cmd_sources(args: argparse.Namespace) -> int:
    print(f"  自建 API：{ResCollection().base}")
    if args.probe:
        try:
            h = ResCollection().health()
            print(f"  /healthz  ok={h.get('ok')}  uptime={h.get('uptime')}s  searches={h.get('searches')}")
        except Exception as exc:  # noqa: BLE001
            print(f"  /healthz  失败：{exc}")
    for name, ok in providers_available().items():
        print(f"  {name:<13} {'可用' if ok else '缺 key（跳过）'}")
    print("  说明：openverse / wikimedia 直连在本网络不通，现在**经自建 API 取**（wikimedia/cleveland/"
          "wellcome/nasa/pixnio/openclipart）；网页通道只作中文本地题材的兜底。")
    return 0


# ---------------------------------------------------------------- 入口

def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass

    parser = argparse.ArgumentParser(description="图片层统一入口：找 / 找对 / 下载 / 登记 / 机检")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("lint-query", help="先诊断查询词（抽象词/纯中文/过长/机构名）")
    p.add_argument("query")
    p.add_argument("--strict", action="store_true", help="有硬问题就 exit 2")
    p.set_defaults(func=cmd_lint_query)

    p = sub.add_parser("shortlist", help="搜→抓缩略图→拼编号联系表（供视觉筛选，不下原图）")
    p.add_argument("query")
    p.add_argument("--slide", default="", help="页码，如 03；同时用作输出目录名")
    p.add_argument("--purpose", default="", help="这页要图干什么，如 封面/章节/证据")
    p.add_argument("--role", default="content", choices=list(ROLE_QUERY_HINTS),
                   help="页面角色，决定这页该要什么构图（cover/section/content/ending）")
    p.add_argument("--count", type=int, default=9, help="看几张（默认 9，一张表看完）")
    p.add_argument("--limit", type=int, default=0, help="API 侧最多保留多少条（默认 max(count,12)）")
    p.add_argument("--sources", nargs="*", help="限定图源：wikimedia cleveland wellcome openverse nasa pixnio openclipart")
    p.add_argument("-o", "--output", required=True, help="图片目录（联系表写在它下面的 _shortlist/<页>/）")
    p.set_defaults(func=cmd_shortlist)

    p = sub.add_parser("search", help="检索并给出可解释的相关度排名")
    p.add_argument("query")
    p.add_argument("--count", type=int, default=8)
    p.add_argument("--source", nargs="*", choices=list(provider_names()))
    p.add_argument("--require-terms", nargs="*", help="实体门，逗号分隔组内别名用 |")
    p.add_argument("--threshold", type=float, default=SCORE_THRESHOLD)
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("pick", help="检索→排名→下载→写清单；或按 shortlist 编号下载")
    p.add_argument("query", nargs="?", default="", help="查询词（用 --from-shortlist 时可省略）")
    p.add_argument("--from-shortlist", default="", help="shortlist 生成的 shortlist.json")
    p.add_argument("--index", type=int, default=0, help="联系表上的编号")
    p.add_argument("--name", required=True, help="保存文件名，如 03_classroom.jpg")
    p.add_argument("--slide", default="")
    p.add_argument("--purpose", default="")
    p.add_argument("-o", "--output", required=True, help="图片目录（清单写在该目录）")
    p.add_argument("--count", type=int, default=8)
    p.add_argument("--source", nargs="*", choices=list(provider_names()))
    p.add_argument("--require-terms", nargs="*")
    p.add_argument("--threshold", type=float, default=SCORE_THRESHOLD)
    p.add_argument("--min-width", type=int, default=1000, help="下载后宽度下限（默认 1000）")
    p.add_argument("--min-height", type=int, default=700, help="下载后高度下限（默认 700）")
    p.set_defaults(func=cmd_pick)

    p = sub.add_parser("plan", help="生成每页配图要求（按蓝图 role 自动置封面/章节页；机检的前提）")
    p.add_argument("--pages", type=int, required=True)
    p.add_argument("--need", default="", help="额外必须配图的页，如 1,3-5,9")
    p.add_argument("--blueprint", default="",
                   help="内容蓝图（05-内容蓝图.json）：按 role 自动置位，缺它会漏封面/章节页")
    p.add_argument("--exempt", default="", help="显式豁免的页，如 1,3；必须配 --exempt-reason")
    p.add_argument("--exempt-reason", default="", help="豁免理由（写进计划，供门禁与交付说明引用）")
    p.add_argument("--out", default="image_plan.json")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("necessity", help="判每页「需不需要图」并把依据写进 image_plan（供 check 机检）")
    p.add_argument("--blueprint", required=True, help="05-内容蓝图.json（要有 no/title/bullets/role）")
    p.add_argument("--plan", default="", help="image_plan.json：给了就对照，--write-plan 则写回")
    p.add_argument("--write-plan", action="store_true", help="把判定/依据写进计划并按判定设 needs_image")
    p.add_argument("--strict", action="store_true", help="与计划不一致时 exit 2")
    p.set_defaults(func=cmd_necessity)

    p = sub.add_parser("check", help="配图门禁：漏图/错图/授权字段/该配没配/不该配硬配")
    p.add_argument("--plan", required=True)
    p.add_argument("--images", required=True)
    p.add_argument("--threshold", type=float, default=SCORE_THRESHOLD)
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("extract", help="从用户材料（pptx/docx/xlsx）里抽图")
    p.add_argument("source")
    p.add_argument("-o", "--output", required=True)
    p.add_argument("--min-bytes", type=int, default=60_000, help="小于这个字节数的图跳过（默认 60 KB）")
    p.add_argument("--min-side", type=int, default=500, help="短边小于这个像素的跳过（默认 500）")
    p.set_defaults(func=cmd_extract)

    p = sub.add_parser("sources", help="看各图库是否可用（--probe 探 API 健康）")
    p.add_argument("--probe", action="store_true", help="请求 /healthz 与真实连通性")
    p.set_defaults(func=cmd_sources)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except FindError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

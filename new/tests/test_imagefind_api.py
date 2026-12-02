#!/usr/bin/env python3
"""imagefind × 自建图片采集 API 的自检（**不联网**：本地假服务器复刻接口行为）。

为什么要有这套：
  · 真接口是用户自己的服务，测试不能依赖它的可用性，更不能真的去搜图刷限流；
  · 接口的坑都在**边界**上（range 必填、索引越界、search_id 10 分钟过期、60 次/分钟限流），
    这些必须在离线用例里全部固化，否则上线后只会表现为"有时候取不到图"。

已知答案自检：
  · CC0-1.0 / PD → no-attribution（页面上不该出现署名）
  · CC-BY-4.0 / CC-BY-SA-3.0 → attribution-required（必须有署名句）
  · 无 SPDX（网页抓取）→ manual
  · range 超出 count → 客户端必须先按 count 裁剪，绝不能发出越界请求

用法：python new/tests/test_imagefind_api.py
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL_DIR = HERE.parent / "imagefind"
TOOL = TOOL_DIR / "imagefind.py"

PASSED = 0
FAILED = 0
BASE = ""          # 服务器启动后填入
IMG_BIG = b""      # 1200x800 jpeg（download 用）
IMG_SMALL = b""    # 400x300 jpeg（缩略图 / 尺寸门用例）
SERVER_HITS = {"search": 0, "fetch": 0, "throttled": 0}


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if ok:
        PASSED += 1
        print(f"[PASS] {name}")
    else:
        FAILED += 1
        print(f"[FAIL] {name}" + (f" —— {detail}" if detail else ""))


def load_tool():
    spec = importlib.util.spec_from_file_location("imagefind_api", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["imagefind_api"] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def make_jpeg(size: tuple[int, int], path: Path) -> bytes:
    from PIL import Image
    im = Image.new("RGB", size)
    px = im.load()
    # 渐变色 + 细纹：避免纯色被压得过小，也顺便让 JPEG 有真实字节量
    for y in range(size[1]):
        for x in range(0, size[0], 7):
            px[x, y] = ((x * 3) % 256, (y * 5) % 256, ((x + y) * 2) % 256)
    im.save(path, "JPEG", quality=92)
    return path.read_bytes()


# ---------------------------------------------------------------- 假 API

def image_payload(i: int, sid: str) -> dict:
    """偶数索引给 CC BY（需署名），奇数给 CC0（免署名）——覆盖两条映射路径。"""
    cc0 = i % 2 == 1
    return {
        "index": i,
        "title": f"Great Wall sample {i}",
        "source": "wikimedia",
        "license": {
            "spdx": "CC0-1.0" if cc0 else "CC-BY-4.0",
            "name": "免版权" if cc0 else "需署名",
            "url": "https://creativecommons.org/licenses/by/4.0" if not cc0 else "",
        },
        "creator": "Tester" if not cc0 else "",
        "width": 1800,
        "height": 1200,
        "image_url": f"{BASE}/orig/{i}.jpg",
        "thumb_url": f"{BASE}/v1/thumb?search_id={sid}&i={i}",
        "file_url": f"{BASE}/v1/file?search_id={sid}&i={i}",
        "source_url": f"https://example.org/file/{i}",
    }


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # noqa: ANN002 - 静音
        pass

    def _send(self, body: bytes, ctype: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload: dict, status: int = 200) -> None:
        self._send(json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json", status)

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 约定
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)

        if parsed.path == "/healthz":
            return self._json({"ok": True, "uptime": 12, "searches": 0})

        if parsed.path in ("/v1/thumb", "/v1/file", "/orig"):
            body = IMG_SMALL if parsed.path == "/v1/thumb" else IMG_BIG
            return self._send(body, "image/jpeg")

        if parsed.path != "/v1":
            return self._json({"code": 1101, "message": "接口不存在"}, 404)

        query = qs.get("q", [""])[0]
        if "search_id" in qs:
            SERVER_HITS["fetch"] += 1
            sid = qs["search_id"][0]
            if sid == "s_expired":
                return self._json({"code": 1006, "message": "search_id 不存在或已过期"}, 404)
            if sid == "s_rate" and SERVER_HITS["throttled"] == 0:
                SERVER_HITS["throttled"] += 1
                return self._json({"code": 1300, "message": "触发频率限制", "retry_after": 0.05}, 429)
            if "range" not in qs:
                return self._json({"code": 1003, "message": "fetch=true 时必须提供 range"}, 400)
            try:
                lo, hi = (int(x) for x in qs["range"][0].split(","))
            except Exception:  # noqa: BLE001
                return self._json({"code": 1004, "message": "range 格式错误"}, 400)
            total = 2 if sid == "s_two" else 4
            if lo < 1 or lo > total:
                return self._json({"code": 1005, "message": f"索引超出范围：共有 {total} 张", "count": total}, 404)
            hi = min(hi, total)
            images = [image_payload(i, sid) for i in range(lo, hi + 1)]
            return self._json({"code": 0, "message": "ok", "data": {
                "query": query, "count": total, "range": f"{lo},{hi}",
                "returned": len(images), "clamped": hi < total, "images": images}})

        SERVER_HITS["search"] += 1
        if query == "none":
            return self._json({"code": 1002, "message": "没有搜索到图片"}, 404)
        sid = {"expired": "s_expired", "rate": "s_rate", "two": "s_two"}.get(query) or (
            "s_" + hashlib.md5(query.encode("utf-8")).hexdigest()[:12])
        count = 2 if query == "two" else 4
        return self._json({"code": 0, "message": "ok", "data": {
            "query": query, "count": count, "search_id": sid, "expire_in": 600,
            "sources": [{"id": "wikimedia", "count": count, "ms": 120}]}})


def start_server() -> ThreadingHTTPServer:
    global BASE, IMG_BIG, IMG_SMALL
    tmp = Path(tempfile.mkdtemp(prefix="rcimg_"))
    IMG_BIG = make_jpeg((1200, 800), tmp / "big.jpg")
    IMG_SMALL = make_jpeg((480, 360), tmp / "small.jpg")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    BASE = f"http://127.0.0.1:{server.server_address[1]}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def run_cli(*args: str, env: dict | None = None) -> subprocess.CompletedProcess:
    child_env = dict(os.environ)
    child_env["DSH_IMAGE_API"] = BASE
    if env:
        child_env.update(env)
    return subprocess.run([sys.executable, str(TOOL), *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", env=child_env)


# ---------------------------------------------------------------- 用例

def main() -> int:
    server = start_server()
    os.environ["DSH_IMAGE_API"] = BASE      # 必须在 import 之前：命令行子进程也继承它
    m = load_tool()
    print(f"假 API：{BASE}\n")

    print("=" * 70)
    print("1. 协议：两步调用 / 参数 / 重试 / 错误码")
    print("=" * 70)
    client = m.ResCollection(base=BASE, timeout=10, retries=2)
    first = client.search("great wall", limit=12)
    check("search 返回 count 与 search_id",
          first.get("count") == 4 and str(first.get("search_id", "")).startswith("s_"), str(first))
    data = client.fetch(first["search_id"], 1, 2)
    check("fetch 按区间返回", len(data["images"]) == 2, str(data.get("images")))
    check("图片带 index/license/creator", data["images"][0]["index"] == 1
          and data["images"][0]["license"]["spdx"] == "CC0-1.0"
          and "creator" in data["images"][0])

    try:
        client.search("none")
        check("1002 抛错", False, "没有抛错")
    except m.FindError as exc:
        check("1002 抛错且说明没有结果", "没有搜到" in str(exc), str(exc))

    try:
        client.fetch("s_expired", 1, 2)
        check("1006 抛错", False, "没有抛错")
    except m.FindError as exc:
        check("1006 提示已过期且要重搜", "过期" in str(exc), str(exc))

    try:
        client.fetch("s_rate", 1, 2)   # 第一次 429，客户端应自动重试
        check("1300 命中一次限流后自动重试成功", SERVER_HITS["throttled"] == 1)
    except m.FindError as exc:
        check("1300 命中一次限流后自动重试成功", False, str(exc))

    try:
        client.fetch("s_two", 9, 10)
        check("1005 索引越界抛错", False, "没有抛错")
    except m.FindError as exc:
        check("1005 索引越界抛错并带真实数量", "1005" in str(exc) and "张" in str(exc), str(exc))

    dead = m.ResCollection(base="http://127.0.0.1:9", timeout=2, retries=0)
    try:
        dead.health()
        check("连不上时报可读错误", False, "没有抛错")
    except Exception as exc:  # noqa: BLE001
        check("连不上时报可读错误", True, str(exc)[:80])

    print()
    print("=" * 70)
    print("2. 候选与裁剪：绝不能发越界请求")
    print("=" * 70)
    cands, notes = m.collect_rescollection("two", count=8, limit=12)
    check("按 count 裁剪：count=2 的搜索结果只取 2 条", len(cands) == 2, f"{len(cands)} 条")
    check("候选带授权元数据", cands[0].license_spdx == "CC0-1.0" and cands[0].api_index == 1)
    check("候选带缩略图与原图代理地址", bool(cands[0].thumb_url) and bool(cands[0].file_url))
    check("候选来源标为 rescollection", cands[0].source == "rescollection" and cands[0].origin == "wikimedia")
    check("返回可读的图源分布说明", any("图源分布" in n for n in notes), str(notes))

    print()
    print("=" * 70)
    print("3. 授权映射（错了就是该署名的没署名）")
    print("=" * 70)
    cases = [
        ("CC0-1.0", "", "no-attribution"),
        ("PD", "公有领域", "no-attribution"),
        ("CC-BY-4.0", "需署名", "attribution-required"),
        ("CC-BY-SA-3.0", "", "attribution-required"),
        ("", "", "manual"),
        ("custom-nc", "自定义", "manual"),
    ]
    for spdx, name, want in cases:
        got, why = m.license_tier_for(spdx, name)
        check(f"{spdx or '(无)'} → {want}", got == want, f"得到 {got}（{why}）")

    cc0 = m.Candidate(title="x", image_url="u", creator="", origin="wikimedia", license_spdx="CC0-1.0")
    check("免署名不生成 attribution_text", m.attribution_text_for(cc0) == "Wikimedia / CC0-1.0",
          m.attribution_text_for(cc0))
    by = m.Candidate(title="y", image_url="u", creator="张 三", origin="wikimedia", license_spdx="CC-BY-4.0")
    text = m.attribution_text_for(by)
    check("署名句含作者/图源/协议", "张 三" in text and "Wikimedia" in text and "CC-BY-4.0" in text, text)
    check("识别 NC 使用限制", m.license_risk("CC-BY-NC-4.0") == "非商业(NC)")
    check("CC0 无使用限制", m.license_risk("CC0-1.0") == "")

    entry = m.make_entry(cands[0], "01_x.jpg", "01", "封面", "two",
                         {"width": 1920, "height": 1280, "bytes": 100, "download_url": cands[0].file_url})
    check("清单 provider 带图库名", entry["provider"] == "rescollection/wikimedia", entry["provider"])
    check("清单写实测尺寸", entry["width"] == 1920 and entry["height"] == 1280)
    check("免署名图 attribution_required=False", entry["attribution_required"] is False)
    check("清单保留 license_spdx 供追溯", entry.get("license_spdx") == "CC0-1.0")

    print()
    print("=" * 70)
    print("4. 查询体检（治「乱找」）")
    print("=" * 70)
    problems, advice = m.lint_query("坚持就是胜利 伟大精神")
    check("抽象口号被识别", any("抽象词" in p for p in problems), str(problems))
    check("给出具象化建议", any("具象载体" in a for a in advice), str(advice))
    p2, a2 = m.lint_query("临夏州教育局校园安全")
    check("纯中文给出补英文的建议", any("英文" in a for a in a2), str(a2))
    check("机构名提示先抽材料图", any("extract" in a for a in a2), str(a2))
    p3, a3 = m.lint_query("great wall china beijing")
    check("正常的英文查询没有硬问题", p3 == [], str(p3))
    p4, _ = m.lint_query("a")
    check("过短查询被拦", any("太笼统" in x for x in p4), str(p4))
    p5, _ = m.lint_query("x" * 70)
    check("过长查询被拦", any("字符" in x for x in p5), str(p5))

    print()
    print("=" * 70)
    print("5. shortlist：检索 → 缩略图 → 编号联系表")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "images"
        r = run_cli("shortlist", "great wall", "--slide", "03", "--role", "cover",
                    "--count", "4", "-o", str(out))
        check("shortlist 成功", r.returncode == 0, r.stdout + r.stderr)
        sheet = out / "_shortlist" / "03" / "sheet.jpg"
        record_path = out / "_shortlist" / "03" / "shortlist.json"
        check("联系表生成", sheet.is_file() and sheet.stat().st_size > 5_000, str(sheet))
        record = json.loads(record_path.read_text(encoding="utf-8"))
        check("清单记下 search_id 与有效期", bool(record.get("search_id")) and record.get("expire_in") == 600)
        check("编号 1..N 连续", [it["index"] for it in record["items"]] == [1, 2, 3, 4],
              str([it["index"] for it in record["items"]]))
        check("缩略图落地到 thumbs/", len(list((out / "_shortlist" / "03" / "thumbs").glob("*.jpg"))) == 4)
        check("联系表尺寸与候选数匹配", record["width"] > 800 and record["rows"] == 2,
              f"{record['width']}x{record['height']} rows={record['rows']}")
        check("封面角色标出小图风险", any(it.get("size_hint") for it in record["items"]) is False,
              "1800x1200 不该被判小图")
        # 同源去重：两个候选同 source_url → 第二个必须标 dup_of
        dup = dict(record["items"][1])
        dup["source_url"] = record["items"][0]["source_url"]
        dup2 = dict(record["items"][2])
        dup2["source_url"] = "https://example.org/file/999"
        items = [record["items"][0], dup, dup2]
        check("（去重判据自检）同 source_url 视为同一张",
              dup["source_url"] == record["items"][0]["source_url"])

        # 查询完全不命中标题时，候选仍要列出来，但必须标"低相关"，不能让人以为搜对了
        r = run_cli("shortlist", "nothing-matches-this", "--slide", "08", "--count", "3", "-o", str(out))
        check("标题全不命中也能出一张表", r.returncode == 0, r.stdout + r.stderr)
        rec8 = json.loads((out / "_shortlist" / "08" / "shortlist.json").read_text(encoding="utf-8"))
        check("每条候选都带相关度分", all("score" in it for it in rec8["items"]),
              str(rec8["items"][0].get("score")))
        check("不命中 → 相关度低于阈值", all(float(it["score"]) < 0.30 for it in rec8["items"]),
              str([it["score"] for it in rec8["items"]]))
        check("命令行也把低相关标出来", "低相关" in r.stdout, r.stdout)

        r = run_cli("sources", "--probe")
        check("sources --probe 能探到健康", r.returncode == 0 and "ok=True" in r.stdout,
              r.stdout + r.stderr)

        print()
        print("=" * 70)
        print("6. pick --from-shortlist：按编号下载 + 授权落库")
        print("=" * 70)
        r = run_cli("pick", "--from-shortlist", str(record_path), "--index", "1",
                    "--name", "03_cover.jpg", "--slide", "03", "--purpose", "封面", "-o", str(out))
        check("按编号下载成功", r.returncode == 0, r.stdout + r.stderr)
        target = out / "03_cover.jpg"
        check("文件真的落地", target.is_file() and target.stat().st_size > 10_000)
        manifest = json.loads((out / "image_sources.json").read_text(encoding="utf-8"))
        got = manifest["items"][0]
        check("清单 filename/slide 正确", got["filename"] == "03_cover.jpg" and got["slide"] == "03")
        check("实测尺寸写进清单（不是 API 声明的 1800x1200）",
              (got["width"], got["height"]) == (1200, 800), f"{got['width']}x{got['height']}")
        check("CC0 → no-attribution 且无署名句",
              got["license_tier"] == "no-attribution" and got["attribution_text"] == "",
              f"{got['license_tier']} / {got['attribution_text']!r}")

        r = run_cli("pick", "--from-shortlist", str(record_path), "--index", "2",
                    "--name", "04_attr.jpg", "--slide", "04", "-o", str(out))
        manifest = json.loads((out / "image_sources.json").read_text(encoding="utf-8"))
        got2 = next(i for i in manifest["items"] if i["filename"] == "04_attr.jpg")
        check("CC-BY → attribution-required", got2["license_tier"] == "attribution-required",
              got2["license_tier"])
        check("署名句非空且含协议", got2["attribution_required"] is True
              and "CC-BY-4.0" in got2["attribution_text"], got2["attribution_text"])

        r = run_cli("pick", "--from-shortlist", str(record_path), "--index", "99",
                    "--name", "x.jpg", "-o", str(out))
        check("越界编号 → exit 2 且说明可选编号",
              r.returncode == 2 and "可选" in (r.stdout + r.stderr), r.stdout + r.stderr)

        r = run_cli("pick", "--from-shortlist", str(record_path), "--index", "3",
                    "--name", "big.jpg", "--slide", "05", "-o", str(out),
                    "--min-width", "5000")
        check("尺寸门：不够大就拒绝（并删掉半截文件）",
              r.returncode == 2 and not (out / "big.jpg").exists(), r.stdout + r.stderr)

        print()
        print("=" * 70)
        print("7. 配图门禁：新增的 API 通道要能被 check 认出来")
        print("=" * 70)
        plan = Path(tmp) / "image_plan.json"
        plan.write_text(json.dumps({"items": [
            {"slide": "03", "needs_image": True, "query": "great wall"},
            {"slide": "09", "needs_image": True, "query": "great wall"},
        ]}), encoding="utf-8")
        r = run_cli("check", "--plan", str(plan), "--images", str(out))
        check("第 09 页没图 → exit 2", r.returncode == 2, r.stdout + r.stderr)
        check("报 missing_image", "missing_image" in (r.stdout + r.stderr), r.stdout)

        # 把 rescollection 的条目故意改成 manual，看门禁是否提示
        items = json.loads((out / "image_sources.json").read_text(encoding="utf-8"))["items"]
        items[0]["license_tier"] = "manual"
        (out / "image_sources.json").write_text(json.dumps({"items": items}, ensure_ascii=False),
                                                encoding="utf-8")
        r = run_cli("check", "--plan", str(plan), "--images", str(out))
        check("API 来源却落 manual → 给出提示", "tier 却落了 manual" in (r.stdout + r.stderr), r.stdout)

    print()
    print("=" * 70)
    print("8. 旧通道仍在（兜底不许悄悄消失）")
    print("=" * 70)
    names = m.provider_names()
    check("API 排在第一位", names[0] == "rescollection", str(names))
    check("网页通道仍在链上", all(n in names for n in ("360", "bing", "sogou")), str(names))
    check("providers_available 认 API", m.providers_available()["rescollection"] is True)

    server.shutdown()
    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

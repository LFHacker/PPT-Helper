#!/usr/bin/env python3
"""imagefind 自检：打分 / 实体门 / 降权 / 抽图 / 门禁 / 清单兼容。

只依赖标准库 + Pillow。**不联网**（检索类断言只测打分与门禁，不测 HTTP）。
已知答案自检：
  · 标题里同时含「思政课」「课堂」→ 高分
  · 标题是「健身房海报印刷」→ 低分
  · 实体门要求「临夏|Linxia」而候选是「兰州的会议」→ 必须淘汰
  · 计划里声明要图但清单没有 → 必须 error（exit 2）

用法：python new/tests/test_imagefind.py
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL_DIR = HERE.parent / "imagefind"
REPO = TOOL_DIR.parent.parent

PASSED = 0
FAILED = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if ok:
        PASSED += 1
        print(f"[PASS] {name}")
    else:
        FAILED += 1
        print(f"[FAIL] {name}" + (f" —— {detail}" if detail else ""))


def load_tool():
    spec = importlib.util.spec_from_file_location("imagefind", TOOL_DIR / "imagefind.py")
    module = importlib.util.module_from_spec(spec)
    # 必须先登记到 sys.modules：imagefind 用了 @dataclass + from __future__ import annotations，
    # dataclasses 会回查模块命名空间拿注解，未登记时得到 None 会直接抛 AttributeError。
    sys.modules["imagefind"] = module
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(TOOL_DIR / "imagefind.py"), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")


def make_png(path: Path, size: tuple[int, int] = (800, 600), color=(200, 120, 60)) -> None:
    from PIL import Image
    Image.new("RGB", size, color).save(path)


def main() -> int:
    m = load_tool()
    print("=" * 70)
    print("1. 查询分词（中文无空格也要能拆）")
    print("=" * 70)
    toks = m.tokenize("思政课 课堂")
    check("中文词被切出", "思政课" in toks and "课堂" in toks, str(toks))
    toks2 = m.tokenize("Linxia education")
    check("英文词被切出", "linxia" in toks2 and "education" in toks2, str(toks2))
    check("无重复词元", len(toks) == len(set(toks)))
    check("长中文段补二字滑窗", any(len(t) == 2 for t in m.tokenize("全面从严治党")), str(m.tokenize("全面从严治党")))

    print()
    print("=" * 70)
    print("2. 相关性打分（已知答案）")
    print("=" * 70)
    good = m.Candidate(title="思政课走进课堂：一堂特别的思政课", image_url="https://x.gov.cn/a/1.jpg")
    bad = m.Candidate(title="健身房海报印刷 广告设计", image_url="https://x.com/2.jpg")
    s_good, hit_good = m.score_candidate("思政课 课堂", good)
    s_bad, _ = m.score_candidate("思政课 课堂", bad)
    check("对口标题得高分（>=0.6）", s_good >= 0.6, f"{s_good} 命中={hit_good}")
    check("无关标题得低分（<=0.2）", s_bad <= 0.2, f"{s_bad}")
    check("对口明显高于无关", s_good > s_bad + 0.3, f"{s_good} vs {s_bad}")
    check("给出命中依据", bool(hit_good))

    phrase = m.Candidate(title="临夏教育系统校园绿化", image_url="https://a/1.jpg")
    scattered = m.Candidate(title="临夏的天气不错 顺便聊聊教育", image_url="https://a/2.jpg")
    s1, _ = m.score_candidate("临夏教育", phrase)
    s2, _ = m.score_candidate("临夏教育", scattered)
    check("整句命中的人更高分", s1 >= s2, f"{s1} vs {s2}")

    print()
    print("=" * 70)
    print("3. 降权词与实体门（防“有图就用”和“用错对象”）")
    print("=" * 70)
    spam = m.Candidate(title="专业办理毕业证成绩单 微信 159", image_url="https://x/1.jpg")
    check("广告词被识别", bool(m.apply_junk_penalty(spam)))
    clean = m.Candidate(title="临夏州教育局召开校园安全会议", image_url="https://x/2.jpg")
    check("正常标题不误伤", m.apply_junk_penalty(clean) == "")

    groups = [["临夏", "linxia"]]
    lanzhou = m.Candidate(title="兰州市教育局召开会议", image_url="https://x/3.jpg", page_url="https://lz.gov.cn/a")
    linxia = m.Candidate(title="临夏州教育局召开会议", image_url="https://x/4.jpg", page_url="https://lx.gov.cn/a")
    check("实体门淘汰错地点", m.require_terms_ok(groups, lanzhou) is False)
    check("实体门放行对的地点", m.require_terms_ok(groups, linxia) is True)
    ranked = m.rank([lanzhou, linxia], "教育局 会议", 5, groups)
    check("rank 结果里不含被实体门淘汰的", all("兰州" not in c.title for c in ranked), str([c.title for c in ranked]))

    print()
    print("=" * 70)
    print("4. 清单字段与 ppt-master 兼容")
    print("=" * 70)
    cand = m.Candidate(title="临夏教育", image_url="https://x/5.jpg", page_url="https://p", source="360")
    info = {"width": 1600, "height": 1200, "bytes": 12345, "sha256": "a" * 64}
    entry = m.make_entry(cand, "01_x.jpg", "01", "hero", "临夏 教育", info)
    required_keys = {"filename", "slide", "purpose", "search_query", "orientation", "provider", "title",
                     "author", "source_page_url", "download_url", "license_name", "license_url",
                     "license_tier", "attribution_required", "width", "height", "attribution_text", "status"}
    check("字段覆盖 ppt-master 的必需键", required_keys.issubset(entry.keys()),
          str(sorted(required_keys - entry.keys())))
    check("写入了相关度与依据", "score" in entry and "matched_terms" in entry)
    # 抓来的网页图（360/bing/搜狗）权利未核实 → 必须落在 manual，不能冒充"免署名图库"
    check("网页抓取图标 manual", entry["license_tier"] == "manual", entry["license_tier"])
    pexels_cand = m.Candidate(title="classroom", image_url="https://images.pexels.com/x.jpg", source="pexels")
    pexels_entry = m.make_entry(pexels_cand, "x.jpg", "01", "hero", "classroom", info)
    check("Pexels 标 no-attribution", pexels_entry["license_tier"] == "no-attribution",
          pexels_entry["license_tier"])

    print()
    print("=" * 70)
    print("5. 配图门禁（必须用图 → 漏图/错图/缺授权都要挡）")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        images = root / "images"
        images.mkdir()
        plan = root / "image_plan.json"
        plan.write_text(json.dumps({"items": [
            {"slide": "01", "needs_image": True, "query": "临夏 教育"},
            {"slide": "02", "needs_image": True, "query": "思政课 课堂"},
            {"slide": "03", "needs_image": False},
        ]}), encoding="utf-8")

        r = run("check", "--plan", str(plan), "--images", str(images))
        check("漏图 → exit 2", r.returncode == 2, r.stdout + r.stderr)
        check("报出 missing_image", "missing_image" in (r.stdout + r.stderr), r.stdout)

        make_png(images / "01_x.jpg")
        (images / "image_sources.json").write_text(json.dumps({"items": [{
            "filename": "01_x.jpg", "slide": "01", "search_query": "临夏 教育",
            "provider": "user-material", "license_name": "user-provided material",
            "license_tier": "manual", "attribution_required": False,
            "download_url": "", "source_page_url": "", "title": "临夏教育系统",
            "score": 1.0,
        }]}), encoding="utf-8")
        r = run("check", "--plan", str(plan), "--images", str(images))
        check("第 1 页达标但第 2 页仍漏 → 仍 exit 2", r.returncode == 2)
        check("只报第 2 页", "第 02 页" in (r.stdout + r.stderr) and "第 01 页" not in (r.stdout + r.stderr),
              r.stdout)

        make_png(images / "02_y.jpg")
        (images / "image_sources.json").write_text(json.dumps({"items": [
            {"filename": "01_x.jpg", "slide": "01", "search_query": "临夏 教育",
             "provider": "user-material", "license_name": "user-provided material",
             "license_tier": "manual", "attribution_required": False, "title": "临夏教育系统", "score": 1.0},
            {"filename": "02_y.jpg", "slide": "02", "search_query": "思政课 课堂",
             "provider": "360", "license_name": "unverified", "license_tier": "manual",
             "attribution_required": False, "title": "健身房海报印刷", "score": 0.0},
        ]}), encoding="utf-8")
        r = run("check", "--plan", str(plan), "--images", str(images))
        check("图与主题不符 → exit 2", r.returncode == 2, r.stdout + r.stderr)
        check("报出 image_topic_mismatch", "image_topic_mismatch" in (r.stdout + r.stderr), r.stdout)

        items = json.loads((images / "image_sources.json").read_text(encoding="utf-8"))["items"]
        items[1].update({"title": "思政课走进课堂", "score": 0.9})
        (images / "image_sources.json").write_text(json.dumps({"items": items}, ensure_ascii=False, indent=1),
                                                   encoding="utf-8")
        r = run("check", "--plan", str(plan), "--images", str(images))
        check("全部达标 → exit 0", r.returncode == 0, r.stdout + r.stderr)
        check("通过时说明覆盖页数", "2 页要求配图" in r.stdout, r.stdout)

        items[1].pop("license_name")
        (images / "image_sources.json").write_text(json.dumps({"items": items}, ensure_ascii=False, indent=1),
                                                   encoding="utf-8")
        r = run("check", "--plan", str(plan), "--images", str(images))
        check("缺授权字段 → exit 2", r.returncode == 2, r.stdout)

    print()
    print("=" * 70)
    print("6. 从用户材料抽图（pptx/docx 内 media）")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        big = root / "big.png"
        make_png(big, (900, 700))
        tiny = root / "tiny.png"
        make_png(tiny, (120, 90), (0, 0, 0))
        deck = root / "材料.pptx"
        with zipfile.ZipFile(deck, "w") as z:
            z.writestr("ppt/media/image1.png", big.read_bytes())
            z.writestr("ppt/media/image2.png", tiny.read_bytes())
            z.writestr("[Content_Types].xml", "<Types/>")
        out = root / "images"
        # 纯色小图压得很小，必须显式放宽字节阈值，否则两张都会先被字节门挡掉
        r = run("extract", str(deck), "-o", str(out), "--min-bytes", "500")
        check("抽图命令成功", r.returncode == 0, r.stdout + r.stderr)
        names = sorted(p.name for p in out.glob("*.png"))
        check("大图被抽出、小图被过滤", names == ["mat_image1.png"], str(names))
        manifest = json.loads((out / "image_sources.json").read_text(encoding="utf-8"))
        check("清单标为 user-material", manifest["items"][0]["provider"] == "user-material")
        check("材料图不要求署名", manifest["items"][0]["attribution_required"] is False)

        fake_pdf = root / "fake.pdf"
        fake_pdf.write_bytes(b"%PDF-1.4 fake")
        r = run("extract", str(fake_pdf), "-o", str(out))
        check("不支持的类型给出明确错误", r.returncode == 2 and "PyMuPDF" in (r.stdout + r.stderr), r.stdout)

    print()
    print("=" * 70)
    print("7. 下载保护：非图片内容不许落地")
    print("=" * 70)
    with tempfile.TemporaryDirectory() as tmp:
        fake = Path(tmp) / "fake.bin"
        fake.write_bytes(b"<html>not an image</html>")
        srv_dir = Path(tmp) / "srv"
        srv_dir.mkdir()
        small = srv_dir / "small.jpg"
        small.write_bytes(b"x" * 100)
        try:
            m.fetch_image(small.as_uri(), Path(tmp) / "out.jpg")
            check("过小内容被拒", False, "没有抛错")
        except m.FindError:
            check("过小内容被拒", True)
        except Exception as exc:  # noqa: BLE001 - file:// 在某些环境不允许
            check("过小内容被拒", "file" in str(exc).lower(), str(exc))

    print()
    print("=" * 70)
    print(f"通过 {PASSED} / {PASSED + FAILED}，失败 {FAILED}")
    print("=" * 70)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

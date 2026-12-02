"""常驻式 PPT 美学训练器：首轮运行后，只要训练数据变化便立即续训。"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, List

from src.aesthetic_engine import DEFAULT_TRAINING_OUTPUT_DIR, run_shadow_training


def _files_under(path: Path, suffixes: Iterable[str]) -> List[Path]:
    allowed = {suffix.lower() for suffix in suffixes}
    if path.is_file():
        return [path] if path.suffix.lower() in allowed else []
    if not path.is_dir():
        return []
    return sorted(item for item in path.rglob("*") if item.is_file() and item.suffix.lower() in allowed)


def _fingerprint(paths: Iterable[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted({item.resolve() for item in paths}, key=lambda item: str(item).lower()):
        try:
            stat = path.stat()
        except OSError:
            continue
        digest.update(str(path).encode("utf-8"))
        digest.update(str(stat.st_size).encode("ascii"))
        digest.update(str(stat.st_mtime_ns).encode("ascii"))
    return digest.hexdigest()


def _rejected_decks(audit_root: Path, fallback: Path) -> List[Path]:
    """从本项目已生成的审计报告中自动吸收真实拒绝样本。"""
    found = {fallback.resolve()} if fallback.is_file() else set()
    for report_path in audit_root.rglob("report.json") if audit_root.is_dir() else []:
        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
            deck = Path(report.get("deck", ""))
            if report.get("verdict") == "REJECT" and deck.is_file() and deck.suffix.lower() == ".pptx":
                found.add(deck.resolve())
        except (OSError, ValueError, TypeError):
            continue
    return sorted(found, key=lambda item: str(item).lower())


def _write_status(path: Path, **payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _log(round_no: int, message: str) -> None:
    """每条 CLI 日志都以时间、轮次和进程存活状态开头。"""
    timestamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %z")
    alive = "是" if os.getpid() > 0 else "否"
    print(f"[{timestamp}] [轮次={round_no}] [进程存活={alive}] {message}", flush=True)


def _prune_runs(output: Path, retain_runs: int, round_no: int) -> None:
    """只清理训练器自行生成的旧 run-* 目录，保留 state 中的已发布 Skill。"""
    if retain_runs < 1 or not output.is_dir():
        return
    runs = sorted((item for item in output.iterdir() if item.is_dir() and item.name.startswith("run-")),
                  key=lambda item: item.stat().st_mtime, reverse=True)
    for stale in runs[retain_runs:]:
        # stale 来自 output 的一层子目录，绝不触及 state/ 或项目其他文件。
        shutil.rmtree(stale)
    if len(runs) > retain_runs:
        _log(round_no, f"已清理 {len(runs) - retain_runs} 个旧训练批次；保留最近 {retain_runs} 个。")


def main() -> int:
    parser = argparse.ArgumentParser(description="常驻 PPT 美学训练器：新数据到达即续训")
    parser.add_argument("--corpus", required=True, help="设计师 PPT 语料库目录")
    parser.add_argument("--skill-dir", default=str(Path("skills") / "8.ppt学习.aesthetic.skill"))
    parser.add_argument("--output", default=DEFAULT_TRAINING_OUTPUT_DIR,
                        help="训练产物根目录（默认与 main.py 模式四一致）")
    parser.add_argument("--audit-root", default="aesthetic_audits", help="交付审计报告目录")
    parser.add_argument("--fallback-reject", help="首轮可用的已拒绝 PPTX")
    parser.add_argument("--poll-seconds", type=int, default=30, help="空闲时的文件变化检查间隔")
    parser.add_argument("--repeat-immediately", action="store_true", help="每轮结束后立刻开始下一轮，不等待数据变化")
    parser.add_argument("--retain-runs", type=int, default=8, help="循环模式保留最近 N 个完整训练批次")
    args = parser.parse_args()

    corpus = Path(args.corpus).resolve()
    skill_dir = Path(args.skill_dir).resolve()
    output = Path(args.output).resolve()
    audit_root = Path(args.audit_root).resolve()
    fallback = Path(args.fallback_reject).resolve() if args.fallback_reject else Path()
    if args.poll_seconds < 5:
        raise ValueError("poll-seconds 不能小于 5，避免无意义忙等。")

    _log(0, "常驻训练器启动。模式=" + ("本轮结束后立即续训" if args.repeat_immediately else "数据变化触发续训"))

    status_path = output / "continuous_worker_status.json"
    previous_fingerprint = ""
    batch = 0
    while True:
        rejected = _rejected_decks(audit_root, fallback)
        inputs = [*_files_under(corpus, (".pptx",)), *_files_under(skill_dir, (".md", ".json")), *_files_under(audit_root, (".json",)), *rejected]
        fingerprint = _fingerprint(inputs)
        should_train = args.repeat_immediately or batch == 0 or fingerprint != previous_fingerprint
        if should_train:
            batch += 1
            _log(batch, f"开始训练；已加载 {len(rejected)} 份拒绝样本。")
            _write_status(status_path, state="running", batch=batch, started_at=datetime.now(timezone.utc).isoformat(), rejected=[str(item) for item in rejected])
            try:
                result = run_shadow_training(str(corpus), str(skill_dir), str(output), [str(item) for item in rejected])
                previous_fingerprint = fingerprint
                _prune_runs(output, args.retain_runs, batch)
                _log(
                    batch,
                    "训练完成："
                    f"promoted={result['promoted']}，shadow_ok={result['shadow_ok']}，"
                    f"基线={result['baseline_score']['score']}，候选={result['candidate_score']['score']}。",
                )
                _write_status(
                    status_path,
                    state="starting_next_batch" if args.repeat_immediately else "waiting_for_new_data",
                    batch=batch,
                    completed_at=datetime.now(timezone.utc).isoformat(),
                    result=result,
                )
            except Exception as exc:
                # 不吞掉失败：保留原因并等待数据或环境修复后再次尝试。
                _log(batch, f"训练异常：{exc}")
                _write_status(status_path, state="error_waiting_for_change", batch=batch, completed_at=datetime.now(timezone.utc).isoformat(), error=str(exc))
                previous_fingerprint = fingerprint
        else:
            _log(batch, "训练数据未变化，继续等待。")
            _write_status(status_path, state="waiting_for_new_data", batch=batch, checked_at=datetime.now(timezone.utc).isoformat())
        if not args.repeat_immediately:
            time.sleep(args.poll_seconds)


if __name__ == "__main__":
    raise SystemExit(main())

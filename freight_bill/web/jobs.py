"""单任务串行队列 + 内存任务表。

设计取舍（本地演示）：
* 只有一个工作线程，避免并发抢台账/抢资源；已有任务在跑时再提交 → Busy；
* 任务表在内存，进程重启即丢；页面靠 job_id 续看当前进程内的任务；
* 人工复核只写 ``run_dir/reviews.json``，不改 ``results.json`` 原文件。
"""

from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from ..io_utils import write_json
from . import service


class BusyError(RuntimeError):
    """已有任务在跑。"""


class NotFoundError(LookupError):
    """任务或记录不存在。"""


class ConflictError(RuntimeError):
    """状态冲突（任务未完成 / 记录无需复核）。"""


class ValidationError(ValueError):
    """入参不合法（驳回无理由、复核结论非法）。"""


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass
class Job:
    """一次运行的运行时状态。"""

    id: str
    engine: str
    run_dir: Path
    files: list[Path]
    status: str = "queued"  # queued | running | succeeded | failed
    stage: str = "排队中"
    files_total: int = 1
    files_done: int = 0
    error: str | None = None
    summary: dict[str, Any] = field(default_factory=dict)
    base_records: list[dict[str, Any]] = field(default_factory=list)
    failures: list[dict[str, Any]] = field(default_factory=list)
    reviews: dict[str, dict[str, Any]] = field(default_factory=dict)
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None

    def elapsed(self) -> float:
        end = self.finished_at if self.finished_at is not None else time.time()
        return round(end - self.started_at, 1)


class JobStore:
    """进程内任务仓库 + 串行工作线程。"""

    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.RLock()
        self._queue: queue.Queue[str] = queue.Queue()
        self._worker = threading.Thread(target=self._run_forever, name="web-worker", daemon=True)
        self._worker.start()

    # ---------------- 内部 ----------------
    def _active_locked(self) -> bool:
        return any(job.status in {"queued", "running"} for job in self._jobs.values())

    def _get_locked(self, job_id: str) -> Job:
        job = self._jobs.get(job_id)
        if job is None:
            raise NotFoundError(job_id)
        return job

    def _persist_reviews(self, job: Job) -> None:
        write_json(job.run_dir / "reviews.json", {"run_id": job.id, "reviews": job.reviews})

    def _run_forever(self) -> None:
        while True:
            job_id = self._queue.get()
            job = self._jobs.get(job_id)
            if job is None:
                self._queue.task_done()
                continue
            try:
                with self._lock:
                    job.status = "running"
                    job.stage = "启动"
                result = service.run_pipeline(
                    job.engine,
                    job.files,
                    job.run_dir,
                    on_progress=lambda stage, done, total, _job=job: self._progress(
                        _job, stage, done, total
                    ),
                )
                base_records = service.build_base_records(result)
                with self._lock:
                    job.base_records = base_records
                    job.summary = dict(result.summary)
                    job.failures = list(result.failures)
                    job.status = "succeeded"
                    job.stage = "完成"
                    job.files_done = job.files_total
                    job.finished_at = time.time()
            except Exception as exc:  # noqa: BLE001 - 任务失败要如实回传，不吞栈到 UI
                with self._lock:
                    job.status = "failed"
                    job.stage = "失败"
                    job.error = str(exc)
                    job.finished_at = time.time()
            finally:
                self._queue.task_done()

    def _progress(self, job: Job, stage: str, done: int, total: int) -> None:
        with self._lock:
            job.stage = stage
            job.files_done = done
            job.files_total = total or job.files_total

    # ---------------- 对外 ----------------
    def busy(self) -> bool:
        with self._lock:
            return self._active_locked()

    def submit(self, engine: str, files: list[Path], run_dir: Path) -> Job:
        """提交一次运行；已有任务在跑时抛 BusyError。"""
        with self._lock:
            if self._active_locked():
                raise BusyError("已有任务在跑，请等它结束")
            job = Job(id=run_dir.name, engine=engine, run_dir=run_dir, files=list(files),
                      files_total=len(files))
            self._jobs[job.id] = job
            self._queue.put(job.id)
            return job

    def status(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self._get_locked(job_id)
            total = job.files_total or 1
            return {
                "job_id": job.id,
                "status": job.status,
                "stage": job.stage,
                "files_done": job.files_done,
                "files_total": job.files_total,
                "progress": round(job.files_done / total, 3),
                "elapsed_s": job.elapsed(),
                "engine": job.engine,
                "summary": job.summary,
                "error": job.error,
            }

    def records(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self._get_locked(job_id)
            return {
                "summary": job.summary,
                "records": service.render_records(job.base_records, job.reviews),
                "failures": job.failures,
            }

    def review(self, job_id: str, index: int, decision: str, reason: str | None) -> dict[str, Any]:
        """记录一次人工复核，返回叠加后的单条记录。"""
        with self._lock:
            job = self._get_locked(job_id)
            if job.status != "succeeded":
                raise ConflictError("任务尚未成功完成，不能复核")
            base = next((r for r in job.base_records if r["index"] == index), None)
            if base is None:
                raise NotFoundError(f"记录 {index} 不存在")
            existing = job.reviews.get(str(index))
            if base.get("base_operation") != "PENDING_REVIEW" and not existing:
                raise ConflictError("该记录无需人工复核")
            if decision not in {"approve", "reject"}:
                raise ValidationError("复核结论只能是 approve 或 reject")
            cleaned = (reason or "").strip()
            if decision == "reject" and not cleaned:
                raise ValidationError("驳回必须填写理由")
            entry = {"index": index, "decision": decision, "reason": cleaned or None, "at": _now()}
            job.reviews[str(index)] = entry
            self._persist_reviews(job)
            return service.render_records([base], {str(index): entry})[0]

    def export(self, job_id: str) -> list[dict[str, Any]]:
        with self._lock:
            job = self._get_locked(job_id)
            return service.export_records(service.render_records(job.base_records, job.reviews))

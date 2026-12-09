"""FastAPI 应用：本地单用户 Web 界面 + JSON API。

路由：
* ``GET  /``                         单页界面
* ``GET  /api/samples``              内置样例
* ``POST /api/runs``                 提交一次运行（样例或上传）
* ``GET  /api/runs/{id}``            进度/状态
* ``GET  /api/runs/{id}/records``    记录 + 汇总 + 失败
* ``POST /api/runs/{id}/records/{i}/review``  人工复核
* ``GET  /api/runs/{id}/export.json``         导出六字段 JSON
* ``GET  /api/runs/{id}/export/report.md``    下载报告
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import service
from .jobs import BusyError, ConflictError, JobStore, NotFoundError, ValidationError

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_UPLOAD_BYTES = 30 * 1024 * 1024  # 单文件上限 30MB

app = FastAPI(title="航运账单助手 · 本地演示", docs_url="/api/docs", redoc_url=None)
store = JobStore()

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class ReviewIn(BaseModel):
    decision: str
    reason: str | None = None


@app.get("/")
def index():
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        return JSONResponse({"detail": "前端未构建：缺少 static/index.html"}, status_code=503)
    return FileResponse(index_file)


@app.get("/api/samples")
def api_samples():
    return {"samples": service.list_samples()}


def _clean_uploads(run_dir: Path, uploads: list[UploadFile]) -> list[Path]:
    """把上传文件落盘到 run_dir/inputs，返回本地路径列表。"""
    saved: list[Path] = []
    for upload in uploads:
        raw = Path(upload.filename or "").name
        if not raw:
            raise ValidationError("上传文件名不能为空")
        data = upload.file.read()
        if len(data) > MAX_UPLOAD_BYTES:
            raise ValidationError(f"文件 {raw} 超过 30MB 上限")
        if not data:
            raise ValidationError(f"文件 {raw} 为空")
        target = run_dir / "inputs" / raw
        counter = 1
        while target.exists():
            target = run_dir / "inputs" / f"{Path(raw).stem}-{counter}{Path(raw).suffix}"
            counter += 1
        target.write_bytes(data)
        saved.append(target)
    return saved


@app.post("/api/runs")
def api_create_run(
    engine: str = Form("offline"),
    sample: str | None = Form(None),
    files: list[UploadFile] | None = File(None),  # noqa: B008 - FastAPI 依赖注入惯例
):
    uploads = [f for f in (files or []) if f and f.filename]
    has_sample = bool(sample)
    if has_sample and uploads:
        raise HTTPException(400, "样例与上传文件只能二选一")
    if not has_sample and not uploads:
        raise HTTPException(400, "请选择一个样例或上传文件")
    if store.busy():
        raise HTTPException(409, "已有任务在跑，请等它结束")

    try:
        service.validate_engine(engine)
        if has_sample:
            sample_obj = service.find_sample(sample or "")
            input_files = [sample_obj.path]
        else:
            input_files = []  # 先占位，落盘后再填

        run_dir = service.prepare_run_dir(service.new_run_id())
        if uploads:
            input_files = _clean_uploads(run_dir, uploads)
        job = store.submit(engine, input_files, run_dir)
        return {"job_id": job.id}
    except BusyError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(400, str(exc)) from exc
    except service.EngineError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.get("/api/runs/{job_id}")
def api_run_status(job_id: str):
    try:
        return store.status(job_id)
    except NotFoundError as exc:
        raise HTTPException(404, f"任务不存在：{job_id}") from exc


@app.get("/api/runs/{job_id}/records")
def api_run_records(job_id: str):
    try:
        return store.records(job_id)
    except NotFoundError as exc:
        raise HTTPException(404, f"任务不存在：{job_id}") from exc


@app.post("/api/runs/{job_id}/records/{index}/review")
def api_review(job_id: str, index: int, body: ReviewIn):
    try:
        record = store.review(job_id, index, body.decision, body.reason)
        return {"record": record}
    except NotFoundError as exc:
        raise HTTPException(404, f"任务或记录不存在：{exc}") from exc
    except ConflictError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValidationError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/runs/{job_id}/export.json")
def api_export(job_id: str):
    try:
        return JSONResponse(store.export(job_id))
    except NotFoundError as exc:
        raise HTTPException(404, f"任务不存在：{job_id}") from exc


@app.get("/api/runs/{job_id}/export/report.md")
def api_export_report(job_id: str):
    try:
        job = store.status(job_id)
    except NotFoundError as exc:
        raise HTTPException(404, f"任务不存在：{job_id}") from exc
    report = service.WEB_OUTPUT_DIR / job["job_id"] / "report.md"
    if not report.exists():
        raise HTTPException(404, "报告尚未生成")
    return FileResponse(report, media_type="text/markdown", filename=f"report-{job_id}.md")


__all__ = ["app", "store"]

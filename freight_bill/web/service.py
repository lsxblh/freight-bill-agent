"""Web 服务层：把一次运行封装成"配置 + 跑流水线 + 产出记录快照"。

职责边界：
* 只调用 ``BillingAgent.run()/write_outputs()``，不复制流水线逻辑；
* 每次运行使用独立的台账副本（``run_dir/ledger_input.json``），原始台账只读；
* 产出记录按"基线记录 + 人工复核"渲染，导出时只保留六字段与审计链。
"""

from __future__ import annotations

import copy
import shutil
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import PROJECT_ROOT, Settings
from ..pipeline import BillingAgent, PipelineResult

SAMPLES_DIR = PROJECT_ROOT / "data" / "samples"
LEDGER_PATH = PROJECT_ROOT / "data" / "ledger" / "existing_bills.json"
WEB_OUTPUT_DIR = PROJECT_ROOT / "output" / "web"

#: 导出给下游 agent 的六字段（严格对齐题目标准输出结构）
EXPORT_KEYS = (
    "operation",
    "document_info",
    "transaction_party",
    "charge_details",
    "financial_attributes",
    "audit_trail",
)

#: 默认记账主体（演示用我司）
DEFAULT_ENTITY = "NEPTUNE SHIPPING LIMITED"


@dataclass(frozen=True)
class Sample:
    """一个内置演示样例。"""

    key: str
    name: str
    filename: str
    kind: str
    needs_ocr: bool

    @property
    def path(self) -> Path:
        return SAMPLES_DIR / self.filename


#: 四个内置样例（与 data/samples 下文件一一对应）
SAMPLES: tuple[Sample, ...] = (
    Sample("pdf2", "账单 2（PDF）", "PDF 示例账单2.pdf", "pdf", False),
    Sample("pdf1", "账单 1（PDF）", "PDF示例账单1.pdf", "pdf", False),
    Sample("image", "图片账单（PNG）", "图片示例.png", "image", True),
    Sample(
        "eml",
        "邮件（EML）",
        "深圳容宇 PRE-ALERT SSZSE26093128 VASINGER LLC 1x40HQ  CNTR NO._ TIIU8975975   MBL NO._ OOLU4055331281  Arrived time 2026-10-30.eml",
        "eml",
        False,
    ),
)


class EngineError(ValueError):
    """引擎参数或配置不满足要求（→ HTTP 400）。"""


def list_samples() -> list[dict[str, Any]]:
    """列出内置样例的元数据（不暴露服务端绝对路径）。"""
    return [
        {
            "key": s.key,
            "name": s.name,
            "kind": s.kind,
            "needs_ocr": s.needs_ocr,
            "exists": s.path.exists(),
        }
        for s in SAMPLES
    ]


def find_sample(key: str) -> Sample:
    """按 key 取样例；不存在抛 EngineError。"""
    for sample in SAMPLES:
        if sample.key == key:
            if not sample.path.exists():
                raise EngineError(f"样例文件不存在：{sample.filename}")
            return sample
    raise EngineError(f"未知样例：{key}")


def new_run_id() -> str:
    """生成一次运行的唯一 id（时间串 + 短随机）。"""
    import time

    return time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]


def prepare_run_dir(run_id: str) -> Path:
    """创建本次运行目录 ``output/web/<run_id>/inputs``。"""
    run_dir = WEB_OUTPUT_DIR / run_id
    (run_dir / "inputs").mkdir(parents=True, exist_ok=True)
    return run_dir


def ensure_ledger_copy(run_dir: Path) -> Path:
    """把原始台账复制为本次运行的只读底册副本。"""
    target = run_dir / "ledger_input.json"
    if LEDGER_PATH.exists():
        shutil.copyfile(LEDGER_PATH, target)
    return target


def validate_engine(engine: str) -> None:
    """同步校验引擎参数（提交前就返回 400，而不是等任务异步失败）。"""
    if engine not in ("offline", "llm"):
        raise EngineError(f"未知引擎：{engine}（可选 offline / llm）")
    if engine == "llm" and not Settings.from_env().llm_api_key:
        raise EngineError("未配置 LLM_API_KEY，无法真跑；请改用离线引擎或配置 .env")


def make_settings(engine: str, run_dir: Path) -> Settings:
    """按引擎构造运行配置。

    offline  —— 纯本地确定性（规则抽取，无 LLM，无 agent key 要求）；
    llm      —— 真实 LLM（抽取 + 综合 agent 提议），必须有可用 key。
    """
    validate_engine(engine)
    ensure_ledger_copy(run_dir)
    overrides: dict[str, Any] = {
        "ledger_path": run_dir / "ledger_input.json",
        "output_dir": run_dir,
        "accounting_entity": DEFAULT_ENTITY,
    }
    if engine == "offline":
        overrides.update(llm_enabled=False, agent_required_key=False)
    elif engine == "llm":
        overrides.update(llm_enabled=True, agent_required_key=True)
    else:
        raise EngineError(f"未知引擎：{engine}（可选 offline / llm）")

    settings = Settings.from_env(**overrides)
    if engine == "llm" and not settings.llm_api_key:
        raise EngineError("未配置 LLM_API_KEY，无法真跑；请改用离线引擎或配置 .env")
    return settings


def run_pipeline(
    engine: str,
    files: list[Path],
    run_dir: Path,
    on_progress: Callable[[str, int, int], None] | None = None,
) -> PipelineResult:
    """跑一次完整流水线并写出四个产物到 run_dir。

    Args:
        engine: offline / llm。
        files: 输入文件列表。
        run_dir: 本次运行目录。
        on_progress: 可选进度回调 (stage, files_done, files_total)。
    """
    settings = make_settings(engine, run_dir)
    agent = BillingAgent(settings)
    if on_progress:
        on_progress("处理中", 0, len(files))
    result = agent.run([str(p) for p in files])
    agent.write_outputs(result, run_dir)
    if on_progress:
        on_progress("收尾", len(files), len(files))
    return result


def build_base_records(result: PipelineResult) -> list[dict[str, Any]]:
    """把每条评估结果展开成界面用的基线记录（尚未叠人工复核）。

    基线里保留 ``base_operation``（流水线原始判定），供复核逻辑判断
    是否允许操作；``operation`` 会在渲染时按复核结果改写。
    """
    records: list[dict[str, Any]] = []
    for index, assessment in enumerate(result.assessments):
        record = assessment.record.to_json_dict()
        record["index"] = index
        record["base_operation"] = assessment.operation
        record["operation"] = assessment.operation
        record["checks"] = list(assessment.checks)
        record["issues"] = [issue.as_dict() for issue in assessment.issues]
        record["confidence"] = assessment.confidence
        record["duplicate_of"] = assessment.duplicate_of
        record["review"] = None
        records.append(record)
    return records


def apply_review(record: dict[str, Any], review: dict[str, Any] | None) -> dict[str, Any]:
    """在记录副本上叠加一次人工复核结论，返回新记录。"""
    if not review:
        return record
    out = copy.deepcopy(record)
    decision = review.get("decision")
    audit = out.setdefault("audit_trail", {})
    audit["human_review"] = {
        "decision": decision,
        "reason": review.get("reason"),
        "at": review.get("at"),
    }
    if decision == "approve":
        out["operation"] = "UPDATE" if audit.get("matched_bill_id") else "CREATE"
    else:
        out["operation"] = "PENDING_REVIEW"
        audit.setdefault("warnings", []).append(f"人工驳回：{review.get('reason') or '未填写理由'}")
    out["review"] = review
    return out


def render_records(
    base_records: list[dict[str, Any]], reviews: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """基线记录 + 复核表 → 界面/导出用的记录列表。"""
    return [apply_review(record, reviews.get(str(record["index"]))) for record in base_records]


def export_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """只保留六字段（导出给下游 agent 的干净结构）。"""
    return [{key: record.get(key) for key in EXPORT_KEYS} for record in records]

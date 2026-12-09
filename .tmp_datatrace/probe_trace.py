"""只读探针：对单张账单跑真实流水线，dump 三层真实对象 + 真实 LLM agent 提议。

配置：抽取走规则（关闭 LLM 抽取，保证与 golden/已交付 results.json 一致），
综合 agent 走真实 ChatAgentLlm（ReAct 提议）。只在进程内 monkeypatch 记录
agent 的 LLM 调用与工具调用轨迹。产物写 .tmp_datatrace/trace.json，跑完即删。
"""

from __future__ import annotations

import dataclasses
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from freight_bill.config import PROJECT_ROOT, Settings
from freight_bill.graph.agents import ChatAgentLlm
from freight_bill.graph.graph import RECURSION_LIMIT
from freight_bill.graph.tools import AgentTools
from freight_bill.harness.runlog import FileLog
from freight_bill.pipeline import BillingAgent
import freight_bill.graph.graph as gmod

TARGET = PROJECT_ROOT / "data" / "samples" / "PDF 示例账单2.pdf"
OUT = PROJECT_ROOT / ".tmp_datatrace" / "trace.json"
EXPECTED_OPS = {"UPDATE": 1, "CREATE": 1, "NO_CHANGE": 1}


def issue_dict(i):
    return dataclasses.asdict(i)


def snapshot(ledger) -> dict:
    return {
        "stats": ledger.stats(),
        "lines": [l.model_dump(mode="json") for l in ledger.lines],
    }


def main() -> int:
    assert TARGET.exists(), f"找不到样例: {TARGET}"
    base = Settings.from_env(include_raw_text_in_report=True)
    ext_settings = dataclasses.replace(base, llm_enabled=False)  # 抽取：纯规则
    print("extractor_llm_enabled=", ext_settings.llm_enabled,
          "| agent model=", base.llm_model, "| base=", base.llm_base_url)

    agent = BillingAgent(ext_settings, agent_llm=ChatAgentLlm(base))
    assert isinstance(agent.agent_llm, ChatAgentLlm), "agent_llm 不是 ChatAgentLlm"
    assert agent.agent_llm.enabled, "agent_llm 未启用（检查 LLM_ENABLED/LLM_API_KEY）"
    assert agent.llm.enabled is False, "抽取器应关闭 LLM（纯规则）"

    before = snapshot(agent.ledger)

    trace = {"segments": [], "llm": [], "tools": []}
    orig_complete = agent.agent_llm.complete

    def wrapped_complete(prompt: str) -> str:
        r = orig_complete(prompt)
        trace["llm"].append({"prompt_len": len(prompt), "prompt_tail": prompt[-2500:], "response": r})
        return r

    agent.agent_llm.complete = wrapped_complete  # type: ignore[assignment]

    orig_dispatch = AgentTools.dispatch

    def wrapped_dispatch(self, name, args):
        res = orig_dispatch(self, name, args)
        trace["tools"].append({"name": name, "args": args or {}, "result": res})
        return res

    AgentTools.dispatch = wrapped_dispatch  # type: ignore[assignment]

    orig_syn = gmod.synthesize_charge

    def wrapped_syn(owner, payload, *, raw):
        c = payload["charge"]
        trace["segments"].append({
            "raw_name": c.raw_name,
            "charge_item": c.charge_item,
            "amount": c.amount,
            "llm_from": len(trace["llm"]),
            "tool_from": len(trace["tools"]),
        })
        return orig_syn(owner, payload, raw=raw)

    gmod.synthesize_charge = wrapped_syn  # type: ignore[assignment]

    entry = FileLog(file=TARGET.name)
    t0 = time.perf_counter()
    raw = None
    documents = None
    pre_assess = []
    final = None
    for snap in agent.graph().stream(
        {"path": TARGET, "entry": entry},
        config={"recursion_limit": RECURSION_LIMIT},
        stream_mode="values",
    ):
        if raw is None and snap.get("raw") is not None:
            raw = snap["raw"]
        if documents is None and snap.get("documents"):
            documents = snap["documents"]
        a = snap.get("assessment")
        if a is not None:
            pre_assess.append(a)
        final = snap
    dur = round(time.perf_counter() - t0, 2)
    final = final or {}

    after = snapshot(agent.ledger)
    records = final.get("records") or []
    assessments = final.get("assessments") or []

    agent.agent_llm.complete = orig_complete  # type: ignore[assignment]
    AgentTools.dispatch = orig_dispatch  # type: ignore[assignment]
    gmod.synthesize_charge = orig_syn  # type: ignore[assignment]

    segs = []
    for idx, s in enumerate(trace["segments"]):
        nxt = trace["segments"][idx + 1] if idx + 1 < len(trace["segments"]) else None
        llm_end = nxt["llm_from"] if nxt else len(trace["llm"])
        tool_end = nxt["tool_from"] if nxt else len(trace["tools"])
        segs.append({
            **{k: s[k] for k in ("raw_name", "charge_item", "amount")},
            "llm": trace["llm"][s["llm_from"]:llm_end],
            "tools": trace["tools"][s["tool_from"]:tool_end],
        })

    def prop_dict(a):
        bl = a.bill_line
        return {
            "operation": a.operation,
            "record": a.record.model_dump(mode="json"),
            "confidence": a.confidence,
            "updates": a.updates,
            "issues": [issue_dict(i) for i in a.issues],
            "bill_line": bl.model_dump(mode="json") if bl is not None else None,
        }

    payload = {
        "meta": {
            "file": TARGET.name,
            "file_path": str(TARGET),
            "entity": base.accounting_entity,
            "extractor_route": "rules（LLM 抽取关闭，与 golden 一致）",
            "agent_route": f"ChatAgentLlm(ReAct) · {base.llm_model}",
            "llm_base_url": base.llm_base_url,
            "duration_s": dur,
            "entry_status": entry.status,
            "entry_documents": entry.documents,
            "entry_records": entry.records,
            "entry_operations": entry.operations,
            "expected_operations": EXPECTED_OPS,
        },
        "raw_document": (raw.model_dump(mode="json") if raw is not None else None),
        "documents": [d.model_dump(mode="json", exclude={"source"}) for d in (documents or [])],
        "charges": [c.model_dump(mode="json") for d in (documents or []) for c in d.charges],
        "agent_segments": segs,
        "proposals_pre_tail": [prop_dict(a) for a in pre_assess],
        "final_records": [r.model_dump(mode="json") for r in records],
        "final_assessments": [prop_dict(a) for a in assessments],
        "ledger_before": before,
        "ledger_after": after,
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    print("--- done ---")
    print("duration_s=", dur, "| llm_calls=", len(trace["llm"]), "| tool_calls=", len(trace["tools"]),
          "| segments=", len(segs))
    print("entry_ops=", entry.operations, "| expected=", EXPECTED_OPS)
    ok = entry.operations == EXPECTED_OPS
    print("GOLDEN_MATCH=", ok)
    for i, r in enumerate(records):
        cd = r.charge_details
        print(f"rec{i}: op={r.operation} item={cd.charge_item} amount={cd.amount} "
              f"agent_conf={r.audit_trail.agent_confidence} role={r.audit_trail.agent_role} "
              f"bill={r.audit_trail.matched_bill_id} changes={r.audit_trail.field_changes}")
    b1 = [l for l in before["lines"] if l["bill_id"] == "BILL-1001"]
    a1 = [l for l in after["lines"] if l["bill_id"] == "BILL-1001"]
    print("BILL-1001 amount before=", b1[0]["amount"] if b1 else None,
          "after=", a1[0]["amount"] if a1 else None)
    print("ledger_before_lines=", len(before["lines"]), "after_lines=", len(after["lines"]))
    print("trace ->", OUT)
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())

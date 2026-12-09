"""把 trace.json 做成单屏步进式动画播放器（不是长文档）。

8 步：原件 -> RawDocument -> ChargeLine -> 综合agent -> 装配提案 -> 尾巴把关 -> 落账 -> 标准输出。
点“下一步/播放”，同一笔数据在每一步变形。数据全部来自 trace.json（探针真跑）。
"""

from __future__ import annotations

import base64
import json
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parent.parent
T = json.loads((ROOT / ".tmp_datatrace" / "trace.json").read_text(encoding="utf-8"))
OUT = ROOT / ".archify" / "datatrace-handling-20261208-181500" / "charge-journey.html"

rec = T["final_records"][0]
charge = next(c for c in T["charges"] if c["amount"] == 65.0 and c["charge_item"] == "Handling Charge")
doc = T["documents"][0]
seg = next(s for s in T["agent_segments"] if s["amount"] == 65.0)
prop = next(p for p in T["proposals_pre_tail"] if p["record"]["charge_details"]["amount"] == 65.0)
tool = seg["tools"][0]["result"]
proposal = (json.loads(seg["llm"][1]["response"]).get("proposal") or {})
raw = T["raw_document"]
before = next(l for l in T["ledger_before"]["lines"] if l["bill_id"] == "BILL-1001")
after = next(l for l in T["ledger_after"]["lines"] if l["bill_id"] == "BILL-1001")
b3003 = next((l for l in T["ledger_after"]["lines"] if l["bill_id"] == "BILL-3003"), {})

DATA = {
    "file": T["meta"]["file"],
    "entity": T["meta"]["entity"],
    "duration": T["meta"]["duration_s"],
    "agent_route": T["meta"]["agent_route"],
    "raw": {
        "kind": raw["kind"], "pages": len(raw["pages"]), "tables": len(raw["tables"]),
        "text_chars": len(raw["text"]), "ocr_source": raw["ocr_source"],
        "sha256": raw["sha256"], "warnings": raw["warnings"],
        "raw_lines": [c["source_line"] for c in T["charges"]],
    },
    "doc": {k: doc.get(k) for k in ("document_type", "reference_no", "document_date", "issuer",
                                    "recipient", "currency", "payment_term", "total", "method")},
    "charge": {k: charge.get(k) for k in ("raw_name", "charge_item", "amount", "currency", "quantity",
                                          "unit_rate", "payment_term", "amount_sign", "confidence", "source_line")},
    "charge_prov": {"locator": charge["provenance"]["locator"], "extractor": charge["provenance"]["extractor"],
                    "ocr_source": charge["provenance"]["ocr_source"]},
    "tool": {
        "matched": tool["matched"], "bill_id": tool["bill_id"], "rule_label": tool["rule_label"],
        "score": round(tool["score"], 3), "candidate_count": tool["candidate_count"],
        "notes": tool["notes"],
        "matched_amount": (tool.get("matched_line") or {}).get("amount"),
        "doc_amount": charge["amount"],
    },
    "proposal": {
        "role": proposal.get("role"), "charge_item": proposal.get("charge_item"),
        "reasons": proposal.get("reasons") or [], "confidence": proposal.get("confidence"),
    },
    "assemble": {
        "operation": prop["operation"], "confidence": prop["confidence"],
        "field_changes": prop["record"]["audit_trail"]["field_changes"],
        "updates": prop["updates"],
    },
    "final": {
        "operation": rec["operation"],
        "document": {k: rec["document_info"].get(k) for k in ("document_type", "reference_no", "document_date")},
        "party": {k: rec["transaction_party"].get(k) for k in ("issuer", "recipient")},
        "charge": {k: rec["charge_details"].get(k) for k in ("charge_item", "amount", "currency", "payment_term")},
        "fin": {k: rec["financial_attributes"].get(k) for k in ("accounting_entity", "posting_type")},
        "confidence": rec["audit_trail"]["confidence"],
        "agent_confidence": rec["audit_trail"]["agent_confidence"],
        "agent_role": rec["audit_trail"]["agent_role"],
        "matched_bill_id": rec["audit_trail"]["matched_bill_id"],
        "match_rule": rec["audit_trail"]["match_rule"],
        "source_snippet": rec["audit_trail"]["source_snippet"],
        "ai_count": len(rec["audit_trail"]["ai_reasoning"]),
    },
    "ledger": {
        "before_amount": before["amount"], "after_amount": after["amount"],
        "before_source": before["source"], "after_source": after["source"],
        "updated_at": after["updated_at"],
        "created_bill": b3003.get("bill_id"), "created_item": b3003.get("charge_item"),
        "created_amount": b3003.get("amount"),
        "lines_before": T["ledger_before"]["stats"]["lines"], "lines_after": T["ledger_after"]["stats"]["lines"],
        "currency": "USD",
    },
}

# 第 0 步直接摆真实原件：把 PDF 第 1 页渲染成图，base64 内嵌（保持单文件自包含）
_PDF = ROOT / "data" / "samples" / "PDF 示例账单2.pdf"
_pdoc = fitz.open(str(_PDF))
PAGE_B64 = base64.b64encode(
    _pdoc[0].get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False).tobytes("png")
).decode("ascii")

TEMPLATE = r"""<!doctype html>
<html lang="zh-CN" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>一票费用的数据旅程 · 动画演示</title>
<style>
*{box-sizing:border-box;}
:root[data-theme="dark"]{
 --bg:#020617;--bg2:#050d1c;--panel:rgba(15,23,42,.6);--panel2:#0a1424;--border:#1e293b;--border2:#2b3f5c;
 --text:#f1f5f9;--muted:#94a3b8;--dim:#64748b;--accent:#34d399;--cyan:#22d3ee;--violet:#a78bfa;--amber:#fbbf24;--rose:#fb7185;
 --code:#0a1120;--chip:#0e1a2e;--shadow:0 24px 60px rgba(0,0,0,.5);--glow:0 0 0 1px rgba(52,211,153,.3),0 0 28px rgba(52,211,153,.18);
}
:root[data-theme="light"]{
 --bg:#eef1f5;--bg2:#e6eaf0;--panel:#ffffff;--panel2:#f7f9fc;--border:#e2e7ee;--border2:#cdd6e1;
 --text:#0f172a;--muted:#5b6474;--dim:#94a0b0;--accent:#059669;--cyan:#0891b2;--violet:#7c3aed;--amber:#d97706;--rose:#e11d48;
 --code:#f6f8fb;--chip:#eef2f7;--shadow:0 16px 40px rgba(15,23,42,.10);--glow:0 0 0 1px rgba(5,150,105,.25),0 0 24px rgba(5,150,105,.12);
}
html,body{margin:0;height:100%;}
body{background:radial-gradient(1200px 700px at 70% -10%,var(--bg2),var(--bg) 60%);color:var(--text);
 font-family:Inter,"Segoe UI",system-ui,-apple-system,"Microsoft YaHei",sans-serif;overflow:hidden;}
.mono,pre,code{font-family:"JetBrains Mono",ui-monospace,Consolas,monospace;}
.app{display:grid;grid-template-columns:236px 1fr;height:100vh;}
/* rail */
.rail{background:linear-gradient(180deg,var(--panel),transparent);border-right:1px solid var(--border);
 padding:24px 18px;display:flex;flex-direction:column;gap:6px;overflow:auto;}
.rail .brand{font-weight:800;font-size:15px;letter-spacing:-.01em;}
.rail .brand b{color:var(--accent);}
.rail .sub{color:var(--muted);font-size:12px;margin-bottom:16px;}
.steps{list-style:none;padding:0;margin:0;position:relative;}
.steps li{display:flex;align-items:flex-start;gap:10px;padding:8px 6px;border-radius:9px;cursor:pointer;color:var(--dim);
 font-size:13px;transition:.25s;position:relative;}
.steps li .dot{width:20px;height:20px;border-radius:50%;border:1.5px solid var(--border2);display:grid;place-items:center;
 font-size:11px;flex:0 0 auto;transition:.25s;background:var(--panel2);}
.steps li:hover{color:var(--text);}
.steps li.done{color:var(--muted);}
.steps li.done .dot{border-color:var(--accent);color:var(--accent);}
.steps li.active{color:var(--text);background:var(--chip);box-shadow:var(--glow);}
.steps li.active .dot{background:var(--accent);border-color:var(--accent);color:#02110c;font-weight:800;}
.steps li .t{line-height:1.35;padding-top:1px;}
.steps li .t small{display:block;color:var(--dim);font-size:10.5px;font-weight:400;}
.rail .foot{margin-top:auto;color:var(--dim);font-size:10.5px;line-height:1.6;padding-top:16px;}
/* main */
.main{position:relative;display:flex;flex-direction:column;min-width:0;padding:20px 30px 18px;}
.topbar{display:flex;align-items:center;gap:14px;margin-bottom:6px;}
.crumb{font-size:12.5px;color:var(--muted);}
.crumb b{color:var(--accent);}
.topbar .sp{flex:1;}
.tbtn{border:1px solid var(--border2);background:var(--panel);color:var(--muted);border-radius:999px;
 padding:5px 12px;font-size:12px;cursor:pointer;}
.tbtn:hover{color:var(--accent);border-color:var(--accent);}
.progress{height:4px;border-radius:999px;background:var(--border);overflow:hidden;margin:8px 0 2px;}
.progress i{display:block;height:100%;width:0;background:linear-gradient(90deg,var(--cyan),var(--accent));transition:width .5s cubic-bezier(.2,.7,.2,1);}
.stage{flex:1;min-height:0;display:flex;align-items:center;justify-content:center;position:relative;}
.caption{margin-top:10px;font-size:14px;color:var(--text);min-height:22px;text-align:center;}
.caption .persp{color:var(--dim);font-size:12px;margin-top:2px;}
.controls{display:flex;align-items:center;gap:12px;margin-top:12px;justify-content:center;}
.controls button{border:1px solid var(--border2);background:var(--panel);color:var(--text);border-radius:10px;
 padding:9px 18px;font-size:14px;cursor:pointer;transition:.2s;}
.controls button:hover{border-color:var(--accent);color:var(--accent);}
.controls #play{background:var(--accent);color:#02110c;border-color:var(--accent);font-weight:700;min-width:96px;}
.controls #play:hover{filter:brightness(1.06);color:#02110c;}
.dots{display:flex;gap:6px;margin-left:8px;}
.dots span{width:7px;height:7px;border-radius:50%;background:var(--border2);cursor:pointer;transition:.2s;}
.dots span.on{background:var(--accent);transform:scale(1.25);}
.hint{color:var(--dim);font-size:11px;margin-left:10px;}
/* generic anims */
.anim{opacity:0;transform:translateY(12px);animation:pop .5s cubic-bezier(.2,.7,.2,1) forwards;animation-delay:var(--d,0s);}
@keyframes pop{to{opacity:1;transform:none;}}
.scene{width:100%;max-width:960px;display:flex;flex-direction:column;align-items:center;gap:16px;}
/* paper */
.paper{width:640px;max-width:92%;background:var(--panel);border:1px solid var(--border);border-radius:14px;
 padding:22px 26px;box-shadow:var(--shadow);position:relative;overflow:hidden;}
.paper .ph{display:flex;justify-content:space-between;color:var(--dim);font-size:11.5px;letter-spacing:.06em;
 text-transform:uppercase;border-bottom:1px dashed var(--border2);padding-bottom:8px;margin-bottom:12px;}
.paper pre{margin:0;font-size:13.5px;line-height:2;color:var(--text);white-space:pre-wrap;}
.pline{display:block;padding:2px 8px;border-radius:6px;transition:.3s;}
.pline.hot{background:linear-gradient(90deg,rgba(52,211,153,.22),rgba(52,211,153,.04));box-shadow:inset 0 0 0 1px var(--accent);}
.pline .ln{color:var(--dim);font-size:11px;margin-right:10px;}
.scan{position:absolute;inset:0;background:linear-gradient(90deg,transparent,rgba(52,211,153,.18),transparent);
 transform:translateX(-100%);animation:scan 1.6s .4s ease-in-out infinite;}
@keyframes scan{0%{transform:translateX(-100%);}60%,100%{transform:translateX(100%);}}
/* 第0步：真实原件图 */
.docwrap{display:grid;grid-template-columns:minmax(0,440px) minmax(0,462px);gap:26px;align-items:center;width:100%;max-width:950px;}
.docpage{position:relative;background:#fff;border:1px solid var(--border2);border-radius:10px;box-shadow:var(--shadow);overflow:hidden;}
.docbadge{position:absolute;top:8px;right:8px;z-index:3;background:rgba(2,6,23,.82);color:var(--accent);
 border:1px solid var(--accent);font-size:10.5px;padding:2px 9px;border-radius:999px;font-family:"JetBrains Mono",monospace;}
.docimg{position:relative;line-height:0;}
.docimg img{width:100%;display:block;}
.hl{position:absolute;border:2px solid var(--accent);background:rgba(52,211,153,.22);border-radius:2px;
 box-shadow:0 0 18px rgba(52,211,153,.55);animation:hlpulse 1.8s ease-in-out infinite;}
@keyframes hlpulse{50%{box-shadow:0 0 30px rgba(52,211,153,.9);background:rgba(52,211,153,.34);}}
.sidelabel{font-size:11.5px;color:var(--dim);letter-spacing:.05em;margin-bottom:9px;}
.sidelns{margin:0;background:var(--code);border:1px solid var(--border);border-radius:10px;padding:13px 15px;
 font-size:11px;line-height:2.15;color:var(--text);white-space:pre;overflow:auto;}
/* 第3步：把一行填成一条记录 */
.fill{width:100%;max-width:760px;display:flex;flex-direction:column;gap:13px;align-items:stretch;}
.fillhead{font-size:12.5px;color:var(--muted);display:flex;align-items:center;gap:8px;flex-wrap:wrap;}
.fillhead code{background:var(--code);border:1px solid var(--border);border-radius:8px;padding:6px 10px;font-size:13px;} 
.tk{padding:1px 4px;border-radius:4px;}
.tk.name{color:var(--cyan);}
.tk.rate{color:var(--amber);}
.tk.qty{color:var(--violet);}
.tk.pc{color:var(--rose);}
.tk.amt{color:var(--accent);font-weight:700;}
.fillhead .dash{color:var(--dim);}
.fillhead .fillto{color:var(--dim);font-size:11.5px;}
.fillform{background:var(--panel);border:1px solid var(--border);border-radius:14px;box-shadow:var(--shadow);overflow:hidden;}
.fillform .fh{display:flex;align-items:center;gap:10px;padding:10px 16px;background:var(--panel2);border-bottom:1px solid var(--border);}
.fillform .fh .obj{font-weight:700;font-size:13px;color:var(--cyan);}
.fillform .fh .ty{font-size:10.5px;color:var(--dim);border:1px solid var(--border2);border-radius:999px;padding:1px 8px;}
.frow{display:grid;grid-template-columns:124px 1fr 214px;gap:12px;align-items:center;padding:9px 16px;border-bottom:1px dotted var(--border);font-size:12.8px;}
.frow:last-child{border-bottom:none;}
.frow .fk{font-family:"JetBrains Mono",monospace;color:var(--cyan);font-size:12px;}
.frow .fv{font-family:"JetBrains Mono",monospace;color:var(--text);}
.frow .fv .raw{color:var(--muted);text-decoration:line-through;text-decoration-color:var(--rose);}
.frow .fv b.hl{color:var(--accent);}
.frow .fhow{color:var(--dim);font-size:11px;text-align:right;}
.mono{font-family:"JetBrains Mono",monospace;}
/* json card */
.jcard{width:700px;max-width:94%;background:var(--panel);border:1px solid var(--border);border-radius:14px;
 box-shadow:var(--shadow);overflow:hidden;}
.jcard .jh{display:flex;align-items:center;gap:10px;padding:10px 16px;background:var(--panel2);border-bottom:1px solid var(--border);}
.jcard .jh .obj{font-weight:700;font-size:13px;color:var(--cyan);}
.jcard .jh .ty{font-size:10.5px;color:var(--dim);border:1px solid var(--border2);border-radius:999px;padding:1px 8px;}
.jcard .jb{padding:12px 18px;}
.jrow{display:grid;grid-template-columns:190px 1fr;gap:14px;padding:5px 0;border-bottom:1px dotted var(--border);font-size:13px;}
.jrow:last-child{border-bottom:none;}
.jrow .k{color:var(--cyan);font-family:"JetBrains Mono",monospace;font-size:12.3px;}
.jrow .v{color:var(--text);font-family:"JetBrains Mono",monospace;font-size:12.3px;word-break:break-all;}
.jrow .v .s{color:var(--accent);}
.jrow .v .n{color:var(--amber);}
.jrow .v .nu{color:var(--rose);}
/* split */
.split{display:grid;grid-template-columns:1fr 1fr;gap:18px;width:100%;max-width:900px;align-items:stretch;}
.split .col{display:flex;flex-direction:column;gap:10px;}
.bigcard{background:var(--panel);border:1px solid var(--border);border-radius:16px;box-shadow:var(--shadow);padding:20px 22px;}
.amount{font-size:44px;font-weight:800;color:var(--accent);letter-spacing:-.02em;line-height:1;}
.amount .cur{font-size:18px;color:var(--muted);margin-left:6px;font-weight:600;}
.morph{display:flex;align-items:center;gap:10px;font-family:"JetBrains Mono",monospace;font-size:13px;flex-wrap:wrap;}
.morph .raw{color:var(--muted);text-decoration:line-through;text-decoration-color:var(--rose);}
.morph .arw{color:var(--accent);font-weight:800;animation:nudge 1s ease-in-out infinite;}
@keyframes nudge{50%{transform:translateX(4px);}}
.morph .std{color:var(--accent);font-weight:700;}
.kv{display:flex;gap:16px;flex-wrap:wrap;margin-top:10px;font-size:12.5px;color:var(--muted);}
.kv b{color:var(--text);font-weight:600;}
.tags{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px;}
.tag{font-size:11px;border:1px solid var(--border2);border-radius:999px;padding:3px 10px;color:var(--muted);font-family:"JetBrains Mono",monospace;}
.tag.hot{color:var(--accent);border-color:var(--accent);}
/* workbench */
.wb{width:760px;max-width:94%;display:flex;flex-direction:column;gap:12px;}
.bubble{border:1px solid var(--border);background:var(--panel);border-radius:14px;box-shadow:var(--shadow);padding:13px 16px;}
.bubble .who{font-size:11px;color:var(--violet);font-weight:700;letter-spacing:.05em;text-transform:uppercase;}
.bubble code{color:var(--cyan);font-size:13.5px;}
.obs{border-left:3px solid var(--accent);background:var(--chip);border-radius:0 12px 12px 0;padding:11px 15px;
 font-size:12.6px;font-family:"JetBrains Mono",monospace;color:var(--muted);line-height:1.7;}
.obs b{color:var(--accent);}
.obs .warn{color:var(--amber);}
.prop{border:1px solid var(--accent);box-shadow:var(--glow);background:var(--panel);border-radius:14px;padding:14px 16px;}
.prop .ph{display:flex;align-items:center;gap:10px;margin-bottom:8px;}
.role{font-family:"JetBrains Mono",monospace;font-size:13px;color:var(--accent);font-weight:700;}
.conf{margin-left:auto;font-family:"JetBrains Mono",monospace;font-size:12.5px;color:var(--amber);}
.reasons{margin:0;padding-left:18px;color:var(--muted);font-size:12.4px;line-height:1.65;}
.reasons li{margin:3px 0;}
/* machine */
.machine{display:flex;align-items:center;gap:16px;width:100%;max-width:900px;justify-content:center;flex-wrap:wrap;}
.inputs{display:flex;flex-direction:column;gap:9px;}
.ichip{background:var(--chip);border:1px solid var(--border2);border-radius:10px;padding:8px 12px;font-size:12.5px;
 font-family:"JetBrains Mono",monospace;color:var(--muted);}
.ichip b{color:var(--cyan);}
.bigarrow{font-size:26px;color:var(--accent);animation:nudge .9s infinite;}
/* record */
.record{width:520px;max-width:92%;background:var(--panel);border:1px solid var(--border);border-radius:16px;box-shadow:var(--shadow);padding:18px 20px;}
.opbadge{display:inline-block;font-family:"JetBrains Mono",monospace;font-weight:800;font-size:13px;color:#02110c;
 background:var(--amber);padding:4px 14px;border-radius:999px;letter-spacing:.04em;}
.rec-row{display:flex;justify-content:space-between;padding:5px 0;font-size:12.8px;border-bottom:1px dotted var(--border);}
.rec-row:last-child{border-bottom:none;}
.rec-row .k{color:var(--dim);}
.rec-row .v{font-family:"JetBrains Mono",monospace;color:var(--text);}
.chg{font-family:"JetBrains Mono",monospace;font-size:13px;}
.chg .old{color:var(--rose);text-decoration:line-through;margin-right:6px;}
.chg .new{color:var(--accent);font-weight:700;margin-left:6px;}
/* checks */
.checks{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;width:100%;max-width:860px;}
.chk{background:var(--panel);border:1px solid var(--border);border-radius:12px;padding:13px;text-align:center;
 opacity:.35;transform:scale(.96);transition:.4s;}
.chk.on{opacity:1;transform:none;border-color:var(--accent);box-shadow:var(--glow);}
.chk .ic{width:26px;height:26px;border-radius:50%;border:1.5px solid var(--border2);margin:0 auto 8px;
 display:grid;place-items:center;color:var(--dim);font-weight:800;transition:.3s;}
.chk.on .ic{background:var(--accent);border-color:var(--accent);color:#02110c;}
.chk .nm{font-size:12.5px;font-weight:700;}
.chk .ds{font-size:11px;color:var(--dim);margin-top:3px;}
.stamp{font-family:"JetBrains Mono",monospace;font-weight:800;font-size:15px;color:var(--accent);
 border:2px solid var(--accent);border-radius:10px;padding:6px 18px;letter-spacing:.12em;transform:rotate(-4deg);
 opacity:0;animation:stamp .5s 2.1s cubic-bezier(.2,1.4,.4,1) forwards;}
@keyframes stamp{0%{opacity:0;transform:rotate(-4deg) scale(2);}100%{opacity:1;transform:rotate(-4deg) scale(1);}}
/* ledger */
.ledger{width:760px;max-width:94%;background:var(--panel);border:1px solid var(--border);border-radius:14px;box-shadow:var(--shadow);overflow:hidden;}
.ltab{width:100%;border-collapse:collapse;font-size:12.8px;}
.ltab th{text-align:left;padding:9px 14px;background:var(--panel2);color:var(--dim);font-weight:600;font-size:10.5px;
 letter-spacing:.05em;text-transform:uppercase;border-bottom:1px solid var(--border);}
.ltab td{padding:9px 14px;border-bottom:1px solid var(--border);font-family:"JetBrains Mono",monospace;font-size:12.3px;}
.ltab tr.flash td{animation:rows 1.6s .5s ease;}
@keyframes rows{0%,40%{background:rgba(52,211,153,.20);}100%{background:transparent;}}
.ltab tr.newrow{opacity:0;animation:slidein .6s 1.1s forwards;}
@keyframes slidein{from{opacity:0;transform:translateX(-24px);background:rgba(52,211,153,.15);}to{opacity:1;transform:none;}}
.arrowamt{color:var(--dim);margin:0 6px;}
.arrowamt .to{color:var(--accent);font-weight:800;}
/* final six fields */
.six{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;width:100%;max-width:900px;}
.fcard{background:var(--panel);border:1px solid var(--border);border-radius:13px;padding:13px 15px;box-shadow:var(--shadow);}
.fcard .fk{font-size:10.5px;color:var(--dim);letter-spacing:.05em;text-transform:uppercase;}
.fcard .fv{margin-top:5px;font-family:"JetBrains Mono",monospace;font-size:12.6px;color:var(--text);word-break:break-all;}
.fcard .fv .hi{color:var(--accent);font-weight:700;}
.fcard .fv .am{color:var(--amber);}
.audit{display:flex;gap:8px;flex-wrap:wrap;justify-content:center;margin-top:14px;}
.achip{font-family:"JetBrains Mono",monospace;font-size:11.5px;border:1px solid var(--border2);border-radius:999px;
 padding:4px 11px;color:var(--muted);}
.achip b{color:var(--accent);}
.done{font-family:"JetBrains Mono",monospace;font-weight:800;color:var(--accent);font-size:13px;letter-spacing:.14em;
 margin-top:12px;opacity:0;animation:pop .5s 1.3s forwards;}
.note{color:var(--dim);font-size:11.5px;text-align:center;}
/* static mode (for screenshot/verification only) */
.nofx .anim{animation:none!important;opacity:1!important;transform:none!important;}
.nofx .stamp,.nofx .done,.nofx .newrow{animation:none!important;opacity:1!important;transform:none!important;}
.nofx .chk{opacity:1!important;transform:none!important;}
.nofx .chk .ic{background:var(--accent)!important;border-color:var(--accent)!important;color:#02110c!important;}
.nofx .bigarrow,.nofx .morph .arw{animation:none!important;}
@media (max-width:880px){.app{grid-template-columns:1fr;}.rail{display:none;}.split,.checks,.six{grid-template-columns:1fr 1fr;}}
</style>
</head>
<body>
<div class="app">
  <aside class="rail">
    <div class="brand">一票费用的<b>数据旅程</b></div>
    <div class="sub">Handling Charge · 65.00 USD</div>
    <ol class="steps" id="steps"></ol>
    <div class="foot">真实单证 PDF 示例账单2.pdf<br>真跑一遍抓下来的每层数据<br><span id="route"></span></div>
  </aside>
  <main class="main">
    <div class="topbar">
      <div class="crumb" id="crumb"></div>
      <div class="sp"></div>
      <button class="tbtn" id="theme">☀ 亮色</button>
    </div>
    <div class="progress"><i id="pbar"></i></div>
    <div class="stage" id="stage"></div>
    <div class="caption" id="caption"></div>
    <div class="controls">
      <button id="prev">◀ 上一步</button>
      <button id="play">▶ 播放</button>
      <button id="next">下一步 ▶</button>
      <div class="dots" id="dots"></div>
      <span class="hint">← → 键切换</span>
    </div>
  </main>
</div>
<script>
const D = __DATA_JSON__;

const META = [
  {t:"原件", s:"你给的那一页 PDF", obj:"PDF 文本层", cap:"先看清楚：左图就是你给我的原件，这一行就是那笔钱。", persp:"它拿到：你给的一页 PDF（左图就是原件）。它不做：不认金额、不知道台账。"},
  {t:"原始对象", s:"RawDocument", obj:"RawDocument", cap:"把纸抄成对象：文字、分页、来源、指纹。", persp:"它拿到：PDF 字节。它不做：不懂业务，只负责留底可追溯。"},
  {t:"费用草稿", s:"ChargeLine · 填一条", obj:"ChargeLine（一条费用）", cap:"把这一行拆成字段，一项一项填进记录。", persp:"它拿到：RawDocument 的文字+费用名字典。它不做：不查台账、不判 AR/AP。"},
  {t:"综合 agent", s:"只提议", obj:"Proposal", cap:"真·大模型进工作台：先查有没有记过账，再交提案。", persp:"它拿到：草稿+原件+台账+主体。它不做：不落账、不定 AR/AP、不给 operation。"},
  {t:"装配提案", s:"死规则", obj:"OutputRecord（草案）", cap:"死规则把建议装配成六字段记录，并算出操作。", persp:"它拿到：agent 角色+认亲事实+方向死规则。它不做：不重猜角色，operation 是规则算的。"},
  {t:"尾巴把关", s:"复查四件事", obj:"Record（已复核）", cap:"尾巴用确定性代码复查四件事，全过才放行。", persp:"它拿到：记录草案+活台账。它不做：不轻信 agent，任一项不过就打回人工。"},
  {t:"落账", s:"写进台账", obj:"Ledger", cap:"落账：BILL-1001 的 40.00 就地变成 65.00。", persp:"它拿到：通过的提案+待写回字段。它不做：不改没要求改的字段，不污染原始台账。"},
  {t:"标准输出", s:"最终 JSON", obj:"OutputRecord", cap:"最后交给财务系统的，就是这条标准 JSON。", persp:"它拿到：落账后的最终记录。它吐出：六字段一条不少。"},
];

const stepsEl = document.getElementById('steps');
const dotsEl = document.getElementById('dots');
META.forEach((m,i)=>{
  const li=document.createElement('li'); li.dataset.i=i;
  li.innerHTML=`<span class="dot">${i+1}</span><span class="t">${m.t}<small>${m.s}</small></span>`;
  li.addEventListener('click',()=>go(i,true)); stepsEl.appendChild(li);
  const d=document.createElement('span'); d.dataset.i=i; d.addEventListener('click',()=>go(i,true)); dotsEl.appendChild(d);
});

function esc(s){return String(s==null?'':s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');}

const S = {};
S[0] = ()=>`<div class="scene"><div class="docwrap">
  <div class="docpage anim">
    <div class="docbadge">原件 · 第 1 页</div>
    <div class="docimg">
      <img alt="${esc(D.file)} 第1页" src="data:image/png;base64,__PAGE_PNG__">
      <div class="hl" style="left:2.6%;top:46.3%;width:94.8%;height:2.5%"></div>
    </div>
  </div>
  <div class="docside">
    <div class="sidelabel anim">PDF 文本层 · 原样抽出这三行</div>
    <pre class="sidelns anim" style="--d:.2s"><span class="pline"><span class="ln">24</span>DESCRIPTION        UNIT RATE   QTY   P/C   DEBIT(+)   CREDIT(-)</span>${D.raw.raw_lines.map((ln,idx)=>
      `<span class="pline ${idx===0?'hot':''}"><span class="ln">${25+idx}</span>${esc(ln)}${idx===0?'   ◀ 本行':''}</span>`).join('')}</pre>
    <div class="tags anim" style="--d:.4s"><span class="tag">${D.raw.pages} 页</span><span class="tag hot">可读文字层</span><span class="tag">${esc(D.raw.ocr_source)}</span></div>
    <div class="note anim" style="--d:.55s;text-align:left">高亮那行就是这笔钱：line 25 · HANDLING CHARGE 65.00</div>
  </div>
</div></div>`;

S[1] = ()=>{
  const rows = [
    ['source', `<span class="s">${esc(D.raw.kind)}</span> / 单文件`],
    ['kind', `<span class="s">pdf</span>`],
    ['pages', `<span class="n">${D.raw.pages}</span>`],
    ['tables', `<span class="n">${D.raw.tables}</span>`],
    ['text', `<span class="n">${D.raw.text_chars}</span> chars（全文已抄下）`],
    ['ocr_source', `<span class="s">${esc(D.raw.ocr_source)}</span>`],
    ['warnings', `[]`],
    ['sha256', `<span class="nu">${esc(D.raw.sha256||'').slice(0,24)}…</span>`],
  ];
  return `<div class="scene"><div class="jcard anim">
    <div class="jh"><span class="obj">RawDocument</span><span class="ty">原始证据层</span><span style="margin-left:auto;color:var(--dim);font-size:11px">models.RawDocument</span></div>
    <div class="jb">${rows.map((r,i)=>`<div class="jrow anim" style="--d:${.1+i*.07}s"><span class="k">${r[0]}</span><span class="v">${r[1]}</span></div>`).join('')}</div>
  </div></div>`;
};

S[2] = ()=>`<div class="scene"><div class="fill">
  <div class="fillhead anim">纸上这一行
    <code><span class="tk name">${esc(D.charge.raw_name)}</span> <span class="dash">-</span> <span class="tk rate">${D.charge.unit_rate.toFixed(2)}</span> <span class="tk qty">${D.charge.quantity.toFixed(2)}</span> <span class="tk pc">C</span> <span class="tk amt">${D.charge.amount.toFixed(2)}</span></code>
    <span class="fillto">→ 一项一项填进记录</span>
  </div>
  <div class="fillform">
    <div class="fh"><span class="obj">ChargeLine</span><span class="ty">一条费用草稿</span><span style="margin-left:auto;color:var(--dim);font-size:11px">models.ChargeLine</span></div>
    <div class="frow anim" style="--d:.15s"><span class="fk">charge_item</span><span class="fv"><span class="raw">${esc(D.charge.raw_name)}</span> → <b class="hl">${esc(D.charge.charge_item)}</b></span><span class="fhow">词表命中，原名另存</span></div>
    <div class="frow anim" style="--d:.32s"><span class="fk">amount</span><span class="fv"><b class="hl">${D.charge.amount.toFixed(2)}</b> ${esc(D.charge.currency)}</span><span class="fhow">← DEBIT(+) 列</span></div>
    <div class="frow anim" style="--d:.48s"><span class="fk">unit_rate</span><span class="fv">${D.charge.unit_rate.toFixed(2)}</span><span class="fhow">← RATE 列</span></div>
    <div class="frow anim" style="--d:.62s"><span class="fk">quantity</span><span class="fv">${D.charge.quantity.toFixed(2)}</span><span class="fhow">← QTY 列</span></div>
    <div class="frow anim" style="--d:.76s"><span class="fk">payment_term</span><span class="fv">${esc(D.charge.payment_term)}</span><span class="fhow">← P/C 列 + 单据 TERMS</span></div>
    <div class="frow anim" style="--d:.9s"><span class="fk">amount_sign</span><span class="fv">${D.charge.amount_sign>0?'+1':'-1'}</span><span class="fhow">← 收费用正 / 冲销用负</span></div>
    <div class="frow anim" style="--d:1.05s"><span class="fk">confidence</span><span class="fv">${D.charge.confidence}</span><span class="fhow">← 布局0.90 + 表头0.04 + 词表0.06</span></div>
    <div class="frow anim" style="--d:1.2s"><span class="fk">source_line</span><span class="fv mono">${esc(D.charge_prov.locator)}</span><span class="fhow">← 回到纸上这一行</span></div>
  </div>
  <div class="note anim" style="--d:1.4s">这张纸一次抽出 3 条费用，这是第 1 条；另两条 1,310.40 / 35.00</div>
</div></div>`;

S[3] = ()=>{
  const reasons = (D.proposal.reasons||[]).map((r,i)=>`<li class="anim" style="--d:${1.0+i*.18}s">${esc(r)}</li>`).join('');
  return `<div class="scene"><div class="wb">
    <div class="bubble anim"><span class="who">agent · 第 1 回合</span><br><code>match_charge()</code> &nbsp;<span style="color:var(--dim)">← 自己去查：这笔记过账没有？</span></div>
    <div class="obs anim" style="--d:.6s">matched=<b>${D.tool.matched}</b> · bill_id=<b>${esc(D.tool.bill_id)}</b> · 规则=<b>${esc(D.tool.rule_label)}</b><br>
      台账金额 <b>${D.tool.matched_amount}</b> / 单据金额 <b>${D.tool.doc_amount}</b> · 同名单据 2 条，按金额最接近选中</div>
    <div class="bubble anim" style="--d:.95s"><span class="who">agent · 第 2 回合</span><br><code>finish</code> &nbsp;<span style="color:var(--dim)">← 事实齐了，交提案</span></div>
    <div class="prop anim" style="--d:1.15s">
      <div class="ph"><span class="role">role = ${esc(D.proposal.role)}</span><span style="color:var(--dim);font-size:12px">charge_item = ${esc(D.proposal.charge_item)}</span><span class="conf">confidence <b data-count="${D.proposal.confidence}" data-from="0" data-dec="2">0.00</b></span></div>
      <ul class="reasons">${reasons}</ul>
    </div>
    <div class="note anim" style="--d:1.9s">注意：提案里没有 operation、没有 AR/AP —— 那是死规则的事</div>
  </div></div>`;
};

S[4] = ()=>{
  const fc = D.assemble.field_changes[0] || {};
  return `<div class="scene"><div class="machine">
    <div class="inputs">
      <div class="ichip anim">agent 角色 <b>${esc(D.proposal.role)}</b></div>
      <div class="ichip anim" style="--d:.15s">认亲 <b>${esc(D.tool.bill_id)}</b> · ${esc(D.tool.rule_label)}</div>
      <div class="ichip anim" style="--d:.3s">方向死规则 <b>issuer → AR</b></div>
    </div>
    <div class="bigarrow anim" style="--d:.4s">➜</div>
    <div class="record anim" style="--d:.55s">
      <div style="display:flex;align-items:center;gap:10px;margin-bottom:10px">
        <span class="opbadge">${esc(D.assemble.operation)}</span>
        <span style="color:var(--dim);font-size:12px">命中台账 + 金额被改写 → 判 UPDATE</span>
      </div>
      <div class="rec-row"><span class="k">charge_item</span><span class="v">${esc(D.charge.charge_item)}</span></div>
      <div class="rec-row"><span class="k">field_changes</span><span class="v chg"><span class="old">${fc.old}</span>→<span class="new">${fc.new}</span> &nbsp;<span style="color:var(--dim)">(${esc(fc.kind||'')})</span></span></div>
      <div class="rec-row"><span class="k">posting_type</span><span class="v" style="color:var(--accent)">AR</span></div>
      <div class="rec-row"><span class="k">综合置信度</span><span class="v"><b data-count="${D.assemble.confidence}" data-from="0" data-dec="2">0.00</b> &nbsp;<span style="color:var(--dim)">(&gt;阈值 0.55)</span></span></div>
    </div>
  </div>
  <div class="note anim" style="--d:1s">operation 不是 agent 给的，是这条死规则按「认亲事实 + 字段变化」算出来的</div></div>`;
};

S[5] = ()=>{
  const cks = [
    ['金额重算','单价×数量、加总、币种 → 一致'],
    ['认亲复查','重新 match_charge 仍是 BILL-1001'],
    ['方向复查','四要素死规则仍判 AR'],
    ['agent 自标置信','0.90 ≥ 0.5，可信'],
  ];
  return `<div class="scene">
    <div class="checks">${cks.map((c,i)=>`<div class="chk" data-d="${.15+i*.35}"><div class="ic">✓</div><div class="nm">${c[0]}</div><div class="ds">${c[1]}</div></div>`).join('')}</div>
    <div class="stamp">PASS · 放行落账</div>
    <div class="note">四项全过才放行；任一项不过 → 降级 PENDING_REVIEW，金额一分不动</div>
  </div>`;
};

S[6] = ()=>`<div class="scene"><div class="ledger anim">
  <table class="ltab">
    <thead><tr><th>bill_id</th><th>费用</th><th>金额 (USD)</th><th>来源</th></tr></thead>
    <tbody>
      <tr class="flash"><td>BILL-1001</td><td>${esc(D.charge.charge_item)}</td>
        <td><span class="arrowamt"><span data-count="${D.ledger.after_amount}" data-from="${D.ledger.before_amount}" data-dec="2">${D.ledger.before_amount.toFixed(2)}</span></span></td>
        <td>${esc(D.ledger.after_source)}</td></tr>
      <tr><td>BILL-1002</td><td>Handling Charge</td><td>35.00</td><td>PDF 示例账单2.pdf</td></tr>
      <tr class="newrow"><td>${esc(D.ledger.created_bill)}</td><td>${esc(D.ledger.created_item)}</td><td>${D.ledger.created_amount.toFixed(2)}</td><td>PDF 示例账单2.pdf（新建）</td></tr>
    </tbody>
  </table>
  <div style="padding:12px 16px;color:var(--muted);font-size:12.5px;border-top:1px solid var(--border)">
    台账 ${D.ledger.lines_before} 行 → ${D.ledger.lines_after} 行 ｜ BILL-1001 来源：${esc(D.ledger.before_source)} → ${esc(D.ledger.after_source)}
  </div>
</div>
<div class="note anim" style="--d:.9s">只写内存里的台账副本，不污染原始台账（要 --write-ledger 才真的写盘）</div></div>`;

S[7] = ()=>{
  const f=D.final;
  return `<div class="scene">
    <div class="six">
      <div class="fcard anim"><div class="fk">operation</div><div class="fv"><span class="hi">${esc(f.operation)}</span></div></div>
      <div class="fcard anim" style="--d:.1s"><div class="fk">document_info</div><div class="fv">${esc(f.document.document_type)} · ${esc(f.document.reference_no)}</div></div>
      <div class="fcard anim" style="--d:.2s"><div class="fk">transaction_party</div><div class="fv">${esc(f.party.issuer)}<br><span style="color:var(--dim)">→ ${esc(f.party.recipient)||'—'}</span></div></div>
      <div class="fcard anim" style="--d:.3s"><div class="fk">charge_details</div><div class="fv">${esc(f.charge.charge_item)} · <span class="am">${f.charge.amount}</span> ${esc(f.charge.currency)}</div></div>
      <div class="fcard anim" style="--d:.4s"><div class="fk">financial_attributes</div><div class="fv">${esc(f.fin.accounting_entity)}<br><span class="hi">${esc(f.fin.posting_type)}</span></div></div>
      <div class="fcard anim" style="--d:.5s"><div class="fk">audit_trail</div><div class="fv">置信 <span class="am">${f.confidence}</span> · agent <span class="am">${f.agent_confidence}</span><br><span style="color:var(--dim)">${f.ai_count} 条推理</span></div></div>
    </div>
    <div class="audit">
      <span class="achip">matched_bill_id <b>${esc(f.matched_bill_id)}</b></span>
      <span class="achip">match_rule <b>${esc(f.match_rule)}</b></span>
      <span class="achip">agent_role <b>${esc(f.agent_role)}</b></span>
      <span class="achip">source_snippet <b>${esc(f.source_snippet)}</b></span>
    </div>
    <div class="done">完成 · 可入账</div>
  </div>`;
};

let cur=-1, playing=false, timer=null;
const stage=document.getElementById('stage'), cap=document.getElementById('caption'),
      pbar=document.getElementById('pbar'), crumb=document.getElementById('crumb'),
      playBtn=document.getElementById('play');

function tweenAll(){
  const nofx = document.documentElement.classList.contains('nofx');
  stage.querySelectorAll('[data-count]').forEach(el=>{
    const to=parseFloat(el.dataset.count), from=parseFloat(el.dataset.from||'0'), dec=parseInt(el.dataset.dec||'0');
    if(nofx){ el.textContent = dec ? to.toFixed(dec) : Math.round(to); return; }
    const t0=performance.now(), dur=900;
    function f(t){let p=Math.min(1,(t-t0)/dur);let v=from+(to-from)*(1-Math.pow(1-p,3));
      el.textContent=dec?v.toFixed(dec):Math.round(v); if(p<1)requestAnimationFrame(f);}
    requestAnimationFrame(f);
  });
  // sequential check lights
  stage.querySelectorAll('.chk').forEach(chk=>{
    if(nofx){ chk.classList.add('on'); return; }
    const d=parseFloat(chk.dataset.d||'0.2')*1000;
    setTimeout(()=>chk.classList.add('on'), d);
  });
}

function go(i, hard){
  i=Math.max(0,Math.min(META.length-1,i)); if(i===cur && !hard) return;
  cur=i;
  document.querySelectorAll('#steps li').forEach((li,k)=>{li.classList.toggle('active',k===i);li.classList.toggle('done',k<i);});
  document.querySelectorAll('#dots span').forEach((d,k)=>d.classList.toggle('on',k===i));
  stage.innerHTML = S[i]();
  cap.innerHTML = META[i].cap + `<div class="persp">${META[i].persp}</div>`;
  crumb.innerHTML = `第 ${i+1} / ${META.length} 步 · 当前对象：<b>${META[i].obj}</b>`;
  pbar.style.width = (i/(META.length-1)*100)+'%';
  tweenAll();
  playBtn.textContent = playing ? '❚❚ 暂停' : (i===META.length-1 ? '↻ 重播' : '▶ 播放');
}

function next(){ if(cur>=META.length-1){ stop(); go(0,true); } else go(cur+1); }
function prev(){ go(cur-1); }
function stop(){ playing=false; clearInterval(timer); timer=null; playBtn.textContent='▶ 播放'; }
function play(){
  if(playing){ stop(); return; }
  if(cur>=META.length-1) go(0,true);
  playing=true; playBtn.textContent='❚❚ 暂停';
  timer=setInterval(()=>{ if(cur>=META.length-1){ stop(); return;} go(cur+1); }, 2600);
}

document.getElementById('next').onclick=()=>{stop();next();};
document.getElementById('prev').onclick=()=>{stop();prev();};
playBtn.onclick=play;
document.addEventListener('keydown',e=>{
  if(e.key==='ArrowRight'){stop();next();}
  else if(e.key==='ArrowLeft'){stop();prev();}
  else if(e.key===' '){e.preventDefault();play();}
});
// theme
const tb=document.getElementById('theme'), root=document.documentElement;
tb.onclick=()=>{const t=root.getAttribute('data-theme')==='dark'?'light':'dark';
  root.setAttribute('data-theme',t); localStorage.setItem('ds2',t);
  tb.textContent = t==='dark'?'☀ 亮色':'☾ 暗色';};
(function(){const s=localStorage.getItem('ds2')||'dark';root.setAttribute('data-theme',s);
  tb.textContent = s==='dark'?'☀ 亮色':'☾ 暗色';})();
document.getElementById('route').textContent = D.agent_route + ' · ' + D.duration + 's';
const _raw = (location.hash||'').slice(1);
if (_raw.endsWith('s')) document.documentElement.classList.add('nofx');
const _h = parseInt(_raw, 10);
go(isNaN(_h) ? 0 : _h, true);
</script>
</body>
</html>"""

html = (TEMPLATE.replace("__DATA_JSON__", json.dumps(DATA, ensure_ascii=False))
        .replace("__PAGE_PNG__", PAGE_B64))
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(html, encoding="utf-8")
print("written:", OUT, OUT.stat().st_size)

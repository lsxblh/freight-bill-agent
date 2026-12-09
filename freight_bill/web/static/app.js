"use strict";

/* 港口夜班 · 货运票据台 — 前端逻辑（零构建，原生 DOM） */

const $ = (sel) => document.querySelector(sel);

const STAGES = ["读进来", "抽取", "综合", "尾巴"];

const ICONS = {
  pdf: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.3"><path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4"/><path d="M9 12h6M9 15h6M9 18h4"/></svg>',
  image: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.3"><rect x="4" y="5" width="16" height="14"/><circle cx="9" cy="10" r="1.6"/><path d="M5 17l4-4 3 3 3-4 4 5"/></svg>',
  eml: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.3"><rect x="3" y="5" width="18" height="14"/><path d="M3 6l9 7 9-7"/></svg>',
  excel: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.3"><rect x="4" y="4" width="16" height="16"/><path d="M4 9h16M4 14h16M9 4v16M15 4v16"/></svg>',
  word: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.3"><path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4"/><path d="M9 11l1.4 6L12 12l1.6 5L15 11"/></svg>',
};

const state = {
  engine: "offline",
  samples: [],
  jobId: null,
  records: [],
  selected: 0,
  timer: null,
  pendingFiles: [],
  busy: false,
};

/* ------------------------------ 基础工具 ------------------------------ */
function toast(msg, isErr) {
  const el = $("#toast");
  el.textContent = msg;
  el.className = "toast show" + (isErr ? " err" : "");
  clearTimeout(el._t);
  el._t = setTimeout(() => (el.className = "toast"), 3200);
}

function fmtAmount(v) {
  if (v === null || v === undefined) return "—";
  return Number(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

/* ------------------------------ 主题 ------------------------------ */
function initTheme() {
  const saved = localStorage.getItem("fb-theme");
  if (saved === "day" || saved === "night") document.body.dataset.theme = saved;
  $("#themeToggle").addEventListener("click", () => {
    const next = document.body.dataset.theme === "day" ? "night" : "day";
    document.body.dataset.theme = next;
    localStorage.setItem("fb-theme", next);
  });
}

/* ------------------------------ 阶段条 ------------------------------ */
function buildStages() {
  const wrap = $("#stageNodes");
  wrap.innerHTML = "";
  STAGES.forEach((name, i) => {
    const node = el("div", "node");
    node.dataset.i = i;
    node.appendChild(el("span", "dot"));
    node.appendChild(el("span", "lab", `0${i + 1} ${name}`));
    wrap.appendChild(node);
  });
}

function setStageMode(mode) {
  const wrap = $("#stageNodes");
  wrap.classList.toggle("running", mode === "running");
  wrap.querySelectorAll(".node").forEach((n) => {
    n.classList.remove("on", "done");
    if (mode === "done") n.classList.add("done");
  });
}

/* ------------------------------ 样例 ------------------------------ */
async function loadSamples() {
  const res = await fetch("/api/samples");
  const data = await res.json();
  state.samples = data.samples || [];
  const list = $("#sampleList");
  list.innerHTML = "";
  state.samples.forEach((s) => {
    const card = el("div", "ticket");
    card.dataset.key = s.key;
    const glyph = el("span", "glyph");
    glyph.innerHTML = ICONS[s.kind] || ICONS.pdf;
    const mid = el("div");
    mid.appendChild(el("div", "k", s.name));
    mid.appendChild(el("div", "m", `${s.kind.toUpperCase()} · ${s.key}`));
    const right = el("div");
    if (s.needs_ocr) right.appendChild(el("span", "neo", "需 OCR"));
    else right.appendChild(el("span", "barcode"));
    card.append(glyph, mid, right);
    card.addEventListener("click", () => {
      if (state.busy) return;
      document.querySelectorAll(".ticket").forEach((t) => t.classList.remove("active"));
      card.classList.add("active");
      state.pendingFiles = [];
      $("#runUpload").style.display = "none";
      $("#fileList").innerHTML = "";
      startRun((fd) => fd.append("sample", s.key));
    });
    list.appendChild(card);
  });
}

/* ------------------------------ 提交与轮询 ------------------------------ */
function setBusy(on) {
  state.busy = on;
  document.querySelectorAll(".ticket").forEach((t) => t.style.pointerEvents = on ? "none" : "");
  $("#runUpload").disabled = on;
  document.querySelectorAll("#engineSwitch button").forEach((b) => (b.disabled = on));
}

function showRunning() {
  $("#empty").classList.add("hidden");
  $("#results").classList.add("hidden");
  $("#runPanel").classList.remove("hidden");
  setStageMode("running");
  $("#ticker").textContent = "流水线运行中…";
  $("#bar").style.width = "18%";
}

function showDone() {
  $("#runPanel").classList.add("hidden");
  $("#results").classList.remove("hidden");
  setStageMode("done");
  $("#ticker").textContent = "完成";
}

async function startRun(addFields) {
  if (state.busy) return;
  setBusy(true);
  showRunning();
  try {
    const fd = new FormData();
    fd.append("engine", state.engine);
    addFields(fd);
    const res = await fetch("/api/runs", { method: "POST", body: fd });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `提交失败（${res.status}）`);
    state.jobId = data.job_id;
    $("#runid").textContent = "RUN " + data.job_id;
    pollStatus();
  } catch (err) {
    setBusy(false);
    $("#runPanel").classList.add("hidden");
    $("#empty").classList.remove("hidden");
    toast(err.message, true);
  }
}

async function pollStatus() {
  try {
    const res = await fetch(`/api/runs/${state.jobId}`);
    const s = await res.json();
    if (!res.ok) throw new Error(s.detail || "读取状态失败");
    $("#runStage").textContent = `${s.stage} · ${s.files_done}/${s.files_total} 文件`;
    $("#runTimes").textContent = `已用 ${s.elapsed_s}s`;
    if (s.status === "succeeded") {
      $("#bar").style.width = "100%";
      await loadRecords();
      showDone();
      setBusy(false);
      toast("处理完成");
    } else if (s.status === "failed") {
      setBusy(false);
      setStageMode("");
      $("#ticker").textContent = "失败";
      $("#runPanel").classList.add("hidden");
      $("#empty").classList.remove("hidden");
      toast("任务失败：" + (s.error || "未知错误"), true);
    } else {
      const p = Math.max(10, Math.round((s.progress || 0) * 100));
      $("#bar").style.width = p + "%";
      state.timer = setTimeout(pollStatus, 700);
    }
  } catch (err) {
    setBusy(false);
    toast(err.message, true);
  }
}

/* ------------------------------ 结果渲染 ------------------------------ */
async function loadRecords() {
  const res = await fetch(`/api/runs/${state.jobId}/records`);
  const data = await res.json();
  state.records = data.records || [];
  state.selected = 0;
  renderSummary(data.summary || {});
  renderLedger();
  renderSheet();
  renderFailures(data.failures || []);
  $("#exportJson").href = `/api/runs/${state.jobId}/export.json`;
  $("#exportMd").href = `/api/runs/${state.jobId}/export/report.md`;
}

function chip(label, value, signal) {
  const c = el("span", "chip" + (signal ? " signal" : ""));
  c.innerHTML = "";
  c.appendChild(document.createTextNode(label + " "));
  const b = el("b", null, value);
  c.appendChild(b);
  return c;
}

function renderSummary(s) {
  const chips = $("#summaryChips");
  chips.innerHTML = "";
  const ops = s.operations || {};
  const posting = s.posting || {};
  const issues = s.issues || {};
  chips.appendChild(chip("文件", s.files ?? 0));
  chips.appendChild(chip("记录", s.records ?? 0));
  chips.appendChild(chip("耗时", `${s.duration_s ?? 0}s`));
  chips.appendChild(chip("UPDATE", ops.UPDATE || 0));
  chips.appendChild(chip("CREATE", ops.CREATE || 0));
  chips.appendChild(chip("NO_CHANGE", ops.NO_CHANGE || 0));
  chips.appendChild(chip("PENDING", ops.PENDING_REVIEW || 0, (ops.PENDING_REVIEW || 0) > 0));
  chips.appendChild(chip("AR", posting.AR || 0));
  chips.appendChild(chip("AP", posting.AP || 0));
  chips.appendChild(chip("校验", `E${issues.error || 0} W${issues.warning || 0} I${issues.info || 0}`, (issues.error || 0) > 0));
  $("#sumLine").textContent = `· 引擎 ${state.engine === "llm" ? "真实 LLM" : "离线确定性"} · ${s.records ?? 0} 条记录`;
}

function opChip(op) {
  const span = el("span", "op " + op, op === "PENDING_REVIEW" ? "PENDING" : op);
  return span;
}

function renderLedger() {
  const body = $("#ledgerBody");
  body.innerHTML = "";
  state.records.forEach((r, i) => {
    const tr = el("tr");
    const amount = r.charge_details?.amount;
    const cur = r.charge_details?.currency || "";
    tr.append(
      el("td", null, i + 1),
      el("td", "ref", r.document_info?.reference_no || "—"),
      el("td", "item", r.charge_details?.charge_item || "—"),
      el("td", "amt", fmtAmount(amount)),
      el("td", null, cur || "—"),
      (() => { const td = el("td"); td.appendChild(opChip(r.operation)); return td; })(),
      el("td", null, r.audit_trail?.confidence != null ? Number(r.audit_trail.confidence).toFixed(2) : (r.confidence != null ? Number(r.confidence).toFixed(2) : "—")),
    );
    if (i === state.selected) tr.classList.add("sel");
    tr.addEventListener("click", () => {
      state.selected = i;
      renderLedger();
      renderSheet();
    });
    body.appendChild(tr);
  });
}

function field(label, value, wide) {
  const wrap = el("div", "field" + (wide ? " wide" : ""));
  wrap.appendChild(el("div", "lab", label));
  wrap.appendChild(el("div", "val", value === null || value === undefined || value === "" ? "—" : String(value)));
  return wrap;
}

function renderSheet() {
  const sheet = $("#sheet");
  sheet.innerHTML = "";
  const r = state.records[state.selected];
  if (!r) {
    sheet.appendChild(el("div", "blank", "选择左侧一条记录查看详情"));
    return;
  }
  const audit = r.audit_trail || {};
  const cd = r.charge_details || {};
  const di = r.document_info || {};
  const tp = r.transaction_party || {};
  const fa = r.financial_attributes || {};

  const head = el("div", "sheet-head");
  const left = el("div");
  left.appendChild(el("div", "t", cd.charge_item || "未命名费用"));
  left.appendChild(el("div", "s", `${di.reference_no || "无编号"} · ${di.document_type || "未知类型"}`));
  head.appendChild(left);
  const stampText = r.review ? (r.review.decision === "approve" ? "APPROVED" : "REJECTED") : (r.base_operation === "PENDING_REVIEW" ? "PENDING" : r.operation);
  const stamp = el("div", "stamp-mark" + (r.review ? " " + (r.review.decision === "approve" ? "approve" : "reject") : ""), stampText);
  head.appendChild(stamp);
  sheet.appendChild(head);

  const fields = el("div", "fields");
  fields.appendChild(field("单据号", di.reference_no));
  fields.appendChild(field("单据类型", di.document_type));
  fields.appendChild(field("单据日期", di.document_date));
  fields.appendChild(field("签发方", tp.issuer));
  fields.appendChild(field("接收方", tp.recipient, true));
  fields.appendChild(field("费用名称", cd.charge_item));
  fields.appendChild(field("金额", cd.amount == null ? "—" : `${fmtAmount(cd.amount)} ${cd.currency || ""}`));
  fields.appendChild(field("付款方式", cd.payment_term));
  fields.appendChild(field("记账主体", fa.accounting_entity));
  fields.appendChild(field("记账方向", fa.posting_type));
  fields.appendChild(field("匹配账单", audit.matched_bill_id));
  fields.appendChild(field("匹配规则", audit.match_rule));
  fields.appendChild(field("综合置信度", audit.confidence == null ? "—" : Number(audit.confidence).toFixed(2)));
  fields.appendChild(field("agent 自评", audit.agent_confidence == null ? "—（确定性路径）" : Number(audit.agent_confidence).toFixed(2)));
  sheet.appendChild(fields);

  // 人工复核区紧贴字段下方（长审计链之前），演示时无需滚动即可操作
  renderReviewSection(sheet, r);

  // 审计链
  sheet.appendChild(el("h4", null, "处理依据 / AUDIT"));
  const notes = el("ul", "notes");
  (audit.ai_reasoning || []).forEach((line) => notes.appendChild(el("li", null, line)));
  if (!audit.ai_reasoning || !audit.ai_reasoning.length) notes.appendChild(el("li", null, "（无）"));
  sheet.appendChild(notes);

  // 字段变更
  if (audit.field_changes && audit.field_changes.length) {
    sheet.appendChild(el("h4", null, "字段变更 / CHANGES"));
    const box = el("div", "changes");
    audit.field_changes.forEach((c) => {
      const row = el("div", "change");
      row.appendChild(el("span", "old", c.old == null ? "空" : String(c.old)));
      row.appendChild(el("span", null, "→"));
      row.appendChild(el("span", "new", c.new == null ? "空" : String(c.new)));
      row.appendChild(el("span", "why", `(${c.field} · ${c.kind === "overwrite" ? "覆盖" : "补全"} · ${c.reason || ""})`));
      box.appendChild(row);
    });
    sheet.appendChild(box);
  }

  // 四项复查
  sheet.appendChild(el("h4", null, "尾巴四项复查 / GATES"));
  const checks = el("div", "checks");
  (r.checks || []).forEach((c) => {
    const item = el("div", "check " + (c.passed ? "pass" : "fail"));
    item.appendChild(el("div", "box", c.passed ? "O" : "X"));
    const body = el("div");
    body.appendChild(el("div", "cname", c.name || c.key));
    body.appendChild(el("div", "cdetail", c.detail || ""));
    item.appendChild(body);
    checks.appendChild(item);
  });
  if (!r.checks || !r.checks.length) checks.appendChild(el("div", "cdetail", "（本记录未执行复查）"));
  sheet.appendChild(checks);

  // 校验问题
  if (r.issues && r.issues.length) {
    sheet.appendChild(el("h4", null, "校验提示 / ISSUES"));
    const box = el("div", "issues");
    r.issues.forEach((it) => {
      const row = el("div", "issue " + (it.level || "info"));
      row.appendChild(el("span", "lvl", (it.level || "").toUpperCase()));
      row.appendChild(document.createTextNode(it.message || ""));
      box.appendChild(row);
    });
    sheet.appendChild(box);
  }

  // 复核结果盖到票面
  if (r.review) {
    const mark = sheet.querySelector(".stamp-mark");
    if (mark) mark.classList.add("anim");
  }
}

function renderReviewSection(sheet, r) {
  const needsReview = r.base_operation === "PENDING_REVIEW" || !!r.review;
  if (!needsReview) return;
  sheet.appendChild(el("h4", null, "人工复核 / REVIEW"));
  if (r.review) {
    const note = el(
      "div",
      "review-note",
      `${r.review.decision === "approve" ? "已通过" : "已驳回"} · ${r.review.at || ""}` +
        (r.review.reason ? " · 理由：" + r.review.reason : "")
    );
    sheet.appendChild(note);
  }
  const reason = document.createElement("input");
  reason.className = "review-reason";
  reason.placeholder = "复核理由（驳回必填，通过可空）";
  sheet.appendChild(reason);
  const bar = el("div", "reviewbar");
  const approve = el("button", "stampbtn", "通过 APPROVE");
  const reject = el("button", "stampbtn reject", "驳回 REJECT");
  approve.addEventListener("click", () => submitReview(r.index, "approve", reason.value));
  reject.addEventListener("click", () => submitReview(r.index, "reject", reason.value));
  bar.append(approve, reject);
  sheet.appendChild(bar);
}

async function submitReview(index, decision, reason) {
  try {
    const res = await fetch(`/api/runs/${state.jobId}/records/${index}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision, reason }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || "复核失败");
    state.records[index] = data.record;
    renderLedger();
    renderSheet();
    toast(decision === "approve" ? "已通过，导出将按 UPDATE/CREATE" : "已驳回，保持 PENDING_REVIEW");
  } catch (err) {
    toast(err.message, true);
  }
}

function renderFailures(failures) {
  const box = $("#failures");
  box.innerHTML = "";
  if (!failures || !failures.length) {
    box.classList.add("hidden");
    return;
  }
  box.classList.remove("hidden");
  box.appendChild(el("h3", null, "失败文件 / FAILURES"));
  failures.forEach((f) => {
    box.appendChild(el("div", null, `${f.file} [${f.stage}] ${f.error || ""}${f.charge ? " · " + f.charge : ""}`));
  });
}

/* ------------------------------ 上传 ------------------------------ */
function initUpload() {
  const drop = $("#drop");
  const input = $("#fileInput");
  drop.addEventListener("click", (e) => {
    if (e.target.id === "runUpload") return;
    input.click();
  });
  input.addEventListener("change", () => setPending(Array.from(input.files || [])));
  ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("hot"); }));
  ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("hot"); }));
  drop.addEventListener("drop", (e) => {
    const files = Array.from(e.dataTransfer?.files || []);
    if (files.length) setPending(files);
  });
  $("#runUpload").addEventListener("click", (e) => {
    e.stopPropagation();
    if (!state.pendingFiles.length) return toast("先选择文件", true);
    startRun((fd) => state.pendingFiles.forEach((f) => fd.append("files", f, f.name)));
  });
}

function setPending(files) {
  state.pendingFiles = files;
  const list = $("#fileList");
  list.innerHTML = "";
  files.forEach((f) => {
    const row = el("div", "f");
    row.appendChild(el("span", null, f.name));
    row.appendChild(el("span", null, (f.size / 1024).toFixed(1) + " KB"));
    list.appendChild(row);
  });
  $("#runUpload").style.display = files.length ? "inline-flex" : "none";
}

/* ------------------------------ 引擎切换 ------------------------------ */
function initEngine() {
  document.querySelectorAll("#engineSwitch button").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (state.busy) return;
      state.engine = btn.dataset.engine;
      document.querySelectorAll("#engineSwitch button").forEach((b) => b.classList.toggle("on", b === btn));
      toast(state.engine === "llm" ? "已切到真实 LLM（较慢，需联网/Key）" : "已切到离线确定性");
    });
  });
}

/* ------------------------------ 启动 ------------------------------ */
(async function boot() {
  initTheme();
  buildStages();
  initEngine();
  initUpload();
  await loadSamples();

  const params = new URLSearchParams(location.search);
  const themeParam = params.get("theme");
  if (themeParam === "day" || themeParam === "night") document.body.dataset.theme = themeParam;

  // ?run=<job_id>：刷新/分享时续看当前进程内的任务
  const jobFromUrl = params.get("run");
  if (jobFromUrl) {
    state.jobId = jobFromUrl;
    $("#runid").textContent = "RUN " + jobFromUrl;
    setBusy(true);
    showRunning();
    pollStatus();
  }
})();

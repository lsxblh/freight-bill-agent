# Web 作为 CLI 之上的适配层，台账只读，导出 JSON 即下游工具输出

在 `BillingAgent.run()/write_outputs()` 之上加一层本地 FastAPI 服务与零构建单页前端（`freight_bill/web/`），不复制流水线逻辑、不引入 React/构建链；每次运行把原始台账复制成 `output/web/<run_id>/ledger_input.json` 作为只读底册，流水线与人工复核都只碰副本，`data/ledger/existing_bills.json` 永不改写；导出接口输出六字段（含 `audit_trail`）数组，作为"本项目最终变成 tool 给 agent 使用"的工具输出；人工复核只把结论写进记录的 `audit_trail.human_review` 与该次运行的 `reviews.json`，通过时把 `operation` 从 `PENDING_REVIEW` 改成 `UPDATE`（有 `matched_bill_id`）或 `CREATE`，驳回时保持 `PENDING_REVIEW` 并追加 warning；`operation` 四值枚举不变。界面只服务本机单用户：单任务串行、内存任务表。

## Considered Options

- React / Vite SPA：被否。演示环境零构建更稳，原生单页足够。
- 复核结论写回原始台账：被否。会破坏"同输入同结果"的可复现性，也无法回放。
- 给 `operation` 增加 `REJECTED` 第五值：被否。会破坏既有输出契约与下游解析。
- Web 层另写一套匹配/校验：被否。两套逻辑必然漂移，违背"复用死规则"。

## Consequences

- 原始台账只读是一等约束：任何需要落账的功能都必须显式另开入口，默认不做。
- 复核痕迹按运行隔离保存在 `reviews.json` 与导出 JSON 内，不污染 `results.json`。
- 任务表在内存，进程重启即丢；页面刷新/分享凭 `?run=<job_id>` 续看当前进程内的任务。
- 并发被刻意限制为单任务；需要并行时属于新决策，需另评估台账竞争。

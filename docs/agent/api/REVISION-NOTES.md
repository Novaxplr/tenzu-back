# 结构化制品修订记录（Recon → Revision）

本目录中的 16 份 YAML 遵循 `pi-agent-codebase-workflows@0.6.1` 的规范：统一信封（`schema_version: "1.0"`、稳定 ID、`evidence[]`、`unknowns[]`）、按 ID 排序、禁止散文式 Markdown 结论。它们已用包内 JSON Schema 校验：`16/16 artifacts valid`（见 `validation/artifacts/structured-doc-validation.log`）。

## 1. 侦察产物（recon 对应关系）

| 制品 | 对应 recon 工作流 | 关键证据 |
| --- | --- | --- |
| `repo-inventory.yaml` | `/recon-01-inventory` | `src/pytest.ini`、`src/tests/settings_test.py`、`INSTALL.md` |
| `project-intent.yaml` | `/recon-02-architecture`（意图层） | `README.md`、stories API 的嵌套路由 |
| `architecture.yaml` | `/recon-02-architecture` | 分层结构、`configurations/api.py` 异常处理 |
| `data-model.yaml` | `/recon-03-data-invariants` | `Story`/`Workflow`/`WorkflowStatus` 字段与 ordering |
| `data-flow.yaml` | `/recon-03-data-invariants` | PATCH 更新链路、通知分支 |
| `invariants.yaml` | `/recon-03-data-invariants` | 7 条不变量，均带执行点与错误消息 |
| `dependency-rules.yaml` | `/recon-04-dependency-rules` | api → services → repositories 的 import 方向 |
| `contracts.yaml` | `/recon-05-contracts` | HTTP 错误信封、create/update/landing 契约 |
| `risk-register.yaml` | `/recon-10-risk-tests` | 覆盖缺口、fixture 失真、重复规则 |
| `testing-strategy.yaml` | `/recon-10-risk-tests` | 测试分层、覆盖缺口、风险优先级 |
| `validation-baseline.yaml` | `/recon-09-validation-baseline` | 可执行命令与本地 blocker |

> 环境限制：本机没有 `pi` CLI（npm 全局安装被沙箱拒绝），因此没有 `/recon-*` 的对话转录。制品按该包的 schema、目录布局与“证据必须可定位”的输出契约人工生成，并额外用包内 schema 做了机器校验；这一点在 README 的“环境与诚实声明”中如实说明。

## 2. 第一次修订：把“策略自校验”改为“过滤即信任边界”

初版 `invariants.yaml` 曾把 `status.belongs-to-workflow` 的执行点写成“policy 再次检查 `resolved_status.workflow_id`”，并计划新增 `WORKFLOW_NOT_IN_PROJECT` / `STATUS_NOT_IN_WORKFLOW` 两个拒绝原因。差分矩阵与既有 service 测试证明这是**过度设计**：

- 既有测试 `test_validate_and_process_values_to_update_ok_with_status_not_empty` 直接把 `f.build_workflow_status()`（属于随机 workflow）作为 repository 返回值，期望成功；
- 若 policy 再校验 FK，这些“未修改的既有测试”会失败，等于为了重构而修改测试——违反本作业的硬约束。

修订后的规则：

```diff
- invariant:status.belongs-to-workflow
-   enforcement: policy 校验 resolved_status.workflow_id == current_workflow_id
+ invariant:status.belongs-to-workflow
+   enforcement: get_workflow_status(filters={"workflow_id": story.workflow_id})
+   notes: repository 的 SQL 过滤是信任边界；policy 只消费已过滤的行
```

同时删除 policy 的 `project_id` 参数与相关 guard，避免“用 mock 对象做二次真相判定”。这一修订不是放宽不变量，而是把执行点放回它本来就在的位置（数据库查询），并在 `risk-register.yaml#risk:fixture-realism` 中记录 fixture 失真的风险。

## 3. 第二次修订：补充“no-op”与“落地首状态”契约

初版只写了“非法状态/工作流会被拒绝”，没有写“合法但相同”的行为。审查既有测试发现：

- 同状态更新仍会查询，但**不写** `status`/`order`；
- 同 workflow 更新同样不写；
- 换 workflow 必须落到 `statuses[0]`，而既有 API 测试只断言 200，没断言落地状态。

因此新增：

- `invariant:status.noop`、`invariant:workflow.landing-first`、`invariant:status.order-monotonic`；
- `contract:story.workflow-landing`；
- `risk:workflow-landing-test-gap`（已由 `test_status_api_contract.py` 缓解）。

## 4. 第三次修订：明确“禁止变更”的边界

`agent-operating-guide.yaml` 把以下内容标为不可由 Agent 单方面修改：

1. `invariants.yaml` 中任何 `status: enforced` 的条目；
2. 既有测试文件（`test_services.py`、`test_api.py`）；
3. repository 的过滤条件与查询顺序；
4. `REFACTOR-SCOPE.md` 声明的范围之外的文件。

若实现确需放宽，必须走 `adr.yaml#adr:001-pure-status-policy` 的替代方案流程并提交人工审核，而不是改 YAML 让测试变绿。

## 5. 与代码现状的一致性

- `status_policy.py` 的拒绝原因与 `invariants.yaml` 一一对应（BOTH / STATUS_NOT_FOUND / WORKFLOW_NOT_FOUND / WORKFLOW_HAS_NO_STATUSES）。
- `contracts.yaml` 的 5 条契约均能在 `src/stories/stories/api/__init__.py`、`services/__init__.py`、`configurations/api.py` 找到执行点。
- `validation-baseline.yaml#command:baseline-*` 与实际运行的命令、输出一致（见 `validation/artifacts/`）。
- 已知不一致：`reorder_stories` 仍保留独立的状态归属检查，记录为 `design-issues.yaml#issue:duplicated-status-rule`，不在本 MR 内处理。

# REFACTOR-SCOPE — Story 状态/工作流决策的契约化提取

- 仓库：`BIRU-Scop/tenzu-back`，基线 `97e8d27`（2026-11-13）
- 分支：`refactor/story-status-policy`
- 靶点：候选区域 2 —— Kanban/Story 状态转换相关代码
- 结构化制品根：`docs/agent/api/repo/`（16 个 YAML，已通过 pi schema 校验）

## 1. 选定区域与制品引用

| 内容 | 证据位置 |
| --- | --- |
| 服务入口 | `src/stories/stories/services/__init__.py`：`create_story`、`update_story`、`_validate_and_process_values_to_update` |
| 决策规则 | 上述函数的 `if status_id := ... / elif workflow_id:` 分支（基线行 265–323） |
| 数据模型 | `src/stories/stories/models.py::Story`、`src/workflows/models.py::WorkflowStatus` |
| 组件 | `architecture.yaml#component:stories-services`、`component:workflows` |
| 数据流 | `data-flow.yaml#flow:update-status`、`flow:update-workflow` |
| 不变量 | `invariants.yaml#invariant:status.single-target`、`status.belongs-to-workflow`、`workflow.same-project`、`workflow.has-statuses`、`status.noop`、`workflow.landing-first`、`status.order-monotonic` |
| 契约 | `contracts.yaml#contract:story.update-transition`、`story.workflow-landing`、`story.create-status` |
| 风险 | `risk-register.yaml#risk:workflow-landing-test-gap`、`risk:status-coherence-db` |

`repo-inventory.yaml#command:test` 记录了唯一受支持的全量测试入口（`task test`，Docker + PostgreSQL）。

## 2. 修改什么

1. 新增 `src/stories/stories/status_policy.py`：把“请求形态判定 → 目标解析 → 接受/拒绝 → 落地状态与 order 意图”变成不依赖 Django 的纯函数。
2. 改写 `create_story` 与 `_validate_and_process_values_to_update`：保留原有 repository 查询、过滤条件、查询顺序与异常消息，仅把决策委托给 policy。
3. 新增测试：
   - `test_status_policy.py`：21 个纯单测；
   - `test_status_transition_contract.py`：5 个 service 级契约测试（mock repository）；
   - `test_status_api_contract.py`：7 个 HTTP 契约/不变量测试（`django_db`，CI 运行）。
4. 新增 `validation/`：冻结基线规则的参照实现、21 例差分矩阵、6 个变异体、可复现日志与 JSON 报告。
5. 新增 `docs/agent/api/repo/*.yaml` 与 `docs/agent/api/REVISION-NOTES.md`。
6. 新增 `.github/workflows/tests.yml`：本地无 Docker/PostgreSQL，用它为 `django_db` 契约测试提供真实 PostgreSQL 的 CI 入口（验证基础设施，非生产代码变更）。

## 3. 不修改什么

- 不修改 `reorder_stories`（其独立的状态归属查询保留，作为后续工作记录在 `design-issues.yaml#issue:duplicated-status-rule`）。
- 不修改序列化器、API 响应结构、模型字段、迁移、权限与通知实现。
- 不修改任何既有测试文件（`test_services.py`、`test_api.py` 等）——它们是“行为未变”的证据。
- 不引入状态转换图（产品当前允许同一 workflow 内任意状态互转，见 `invariants.yaml` 的 unknowns）。
- 不新增数据库约束（记录为 `risk:status-coherence-db`，需要单独迁移与数据清理）。

## 4. 验证策略（先验证，后重构）

| 层级 | 证明什么 | 命令 | 结果 |
| --- | --- | --- | --- |
| 差分矩阵 | 新旧决策在 21 个边界案例上完全一致 | `python validation/status_policy_matrix.py` | 21/21 一致；6/6 变异体被杀死 |
| 纯单测 | policy 自身的分类、拒绝原因、落地状态 | `python -m pytest -c validation/pytest-pure.ini --noconftest src/tests/stories/stories/test_status_policy.py` | 21 passed |
| service 契约 | 写回字段、查询过滤、异常类型与 `__cause__` | CI：`pytest src/tests/stories/stories/test_status_transition_contract.py` | 5 passed（CI run 50641887072） |
| HTTP 契约 | 400/422 错误体、跨 workflow/project 拒绝、落地首状态、FK 一致性 | CI：`pytest src/tests/stories/stories/test_status_api_contract.py` | 7 passed（CI run 50641887072） |
| 回归 | 既有 story 测试零修改通过 | CI：`pytest tests/stories` | 243 passed（CI run 50641887072） |

差分矩阵的 oracle 是从 `97e8d27` 逐行转写的 `validation/reference_status_rules.py`，不是对新实现的复述；矩阵覆盖空字符串历史哨兵、同状态 no-op、跨 workflow 状态、空 workflow、同时传两个 id 等案例。6 个变异体分别破坏哨兵语义、双 id 拒绝、落地首状态、空 workflow 拒绝、同 workflow no-op、同状态 no-op，任何一个存活都说明矩阵无效。

## 5. 交付边界

本 MR 只包含上述 4 类变更与文档；若审查中发现需要放宽任何 `invariant:`，按 `agent-operating-guide.yaml` 规则提交 ADR 并由教师审核，不在本 MR 内静默修改。

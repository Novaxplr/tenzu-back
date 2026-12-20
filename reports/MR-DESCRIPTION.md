# MR: refactor(stories): extract story status transitions into a pure policy

- 分支：`refactor/story-status-policy` → `main`
- 基线：`97e8d27`
- 范围文档：`REFACTOR-SCOPE.md`
- 结构化制品：`docs/agent/api/repo/`（16 份，schema 校验通过）

## 1. 这个 MR 做什么

把 Story 创建/更新时“状态与工作流如何决定”的隐式规则，从 `services/__init__.py` 的 `if/elif` 控制流中提取为纯函数 `stories.stories.status_policy`，并用**冻结 oracle + 21 例差分矩阵 + 6 个变异体**证明行为等价。服务层保留原有 repository 查询、过滤条件、查询顺序、异常类型与消息，因此对外 HTTP 行为不变。

不追求“更优雅的代码”：这是一个**行为保持（behaviour-preserving）**重构，优化目标是可验证性与可审查性。

## 2. 变更清单

| 文件 | 类型 | 说明 | 关联 ID |
| --- | --- | --- | --- |
| `src/stories/stories/status_policy.py` | 新增 | 纯决策模块：`classify_request`、`plan_update`、`plan_creation`；无 Django import | `adr:001-pure-status-policy` |
| `src/stories/stories/services/__init__.py` | 修改 | `create_story`、`_validate_and_process_values_to_update` 委托 policy；新增 `_raise_transition_rejection` 映射历史异常 | `contract:story.update-transition`、`contract:story.create-status` |
| `src/tests/stories/stories/test_status_policy.py` | 新增 | 21 个纯单测 | `invariant:status.single-target` 等 |
| `src/tests/stories/stories/test_status_transition_contract.py` | 新增 | 5 个 service 契约测试（mock repository） | `contract:story.workflow-landing` |
| `src/tests/stories/stories/test_status_api_contract.py` | 新增 | 7 个 HTTP 契约/不变量测试（`django_db`，CI） | `invariant:status.belongs-to-workflow` |
| `validation/reference_status_rules.py` | 新增 | 从 97e8d27 转写的冻结 oracle | `validation-baseline.yaml#command:baseline-matrix` |
| `validation/status_policy_matrix.py` | 新增 | 21 例差分 + 6 变异体 | 同上 |
| `validation/pytest-pure.ini` | 新增 | 无 Django 的 pytest 配置 | — |
| `validation/artifacts/*` | 新增 | 原始日志与 JSON 报告 | `ev:val.report` |
| `.gitignore` | 修改 | 忽略 `.tmp/`、pytest 临时缓存与生成的变异体；放行 `validation/artifacts/*.log` 证据 | — |
| `docs/agent/api/**` | 新增 | 结构化制品与修订记录 | `repo:tenzu-back.invariants` |

**没有修改**：任何既有测试、`reorder_stories`、序列化器、模型/迁移、权限、通知实现、`src/workflows`。

## 3. 行为契约（逐条对应验证）

| 契约 | 行为 | 由什么证明 |
| --- | --- | --- |
| `contract:story.create-status` | 创建时状态必须属于路径 workflow，否则 400 `invalid-status-error` / msg `The provided status is not valid.` | `test_status_api_contract.py::test_create_story_with_status_of_another_workflow_is_rejected` + 纯单测 create 分支 |
| `contract:story.update-transition` | 单目标；状态必须在当前 workflow；workflow 必须在同 project；同时传两者 -> `InvalidStatusError` | 矩阵 `both_ids`、`status_from_other_workflow`、`workflow_from_other_project`；service 契约 |
| `invariant:status.noop` | 同状态 / 同 workflow -> 不重写 `status`、`order` | 矩阵 `same_status`、`same_workflow`；变异体 `same-*-treated-as-change` 被杀死 |
| `invariant:workflow.landing-first` | 换 workflow -> 落到目标 `statuses[0]`，`order = DEFAULT_ORDER_OFFSET + latest` | 矩阵 `workflow_change`；API 测试断言响应与刷新后的 `status_id` |
| `invariant:workflow.has-statuses` | 目标 workflow 为空 -> 400 `workflow-has-not-statuses-error` | 矩阵 `workflow_without_statuses`；API 测试 |
| `contract:http.error-envelope` | 400 `{error:{code:"bad-request",detail:<kebab>,msg:<message>}}` | 既有 handler 未改；API 测试断言 `detail` |
| `invariant:status.belongs-to-workflow` | 持久化后 `story.status.workflow_id == story.workflow_id` | API 不变量 sweep（4 次移动后刷新断言） |

## 4. 验证结果

本地（无 Docker / 无 PostgreSQL）：

```
pure pytest ......... 21 passed in 0.13s
differential ........ 21/21 cases match; 6/6 mutants killed
schema validation ... 16/16 artifacts valid
py_compile .......... ok
```

日志：`validation/artifacts/pure-pytest.log`、`matrix.log`、`structured-doc-validation.log`、`status-policy-baseline.json`。

CI（GitHub Actions，`pytest tests/stories`，postgres:17 + Node 22）：

```
243 passed, 248 warnings in 10.74s
```

CI run `50641887072`（job `156263701996`）已跑绿，覆盖：`test_status_transition_contract.py`（5）、`test_status_api_contract.py`（7）、`test_status_policy.py`（21）与既有 `test_services.py` / `test_api.py` 的零修改回归。`django_db` 结论由此 CI 给出，而非本地声称。

## 5. 审查者重点看什么

1. **查询是否仍是原来那一条**：状态查询 `filters={"workflow_id": story.workflow_id}`；workflow 查询 `filters={"project_id": story.project_id, "id": workflow_id}, prefetch_related=["statuses"]`。
2. **异常消息是否逐字一致**：四条消息在 `_raise_transition_rejection` 与 `invariants.yaml` 中对齐。
3. **`statuses` 是否只在 workflow 真正变化时才 materialize**：保持原实现的懒访问语义（`if workflow.id != story.workflow_id`）。
4. **是否有“只改测试让测试变绿”**：`git diff --stat 97e8d27...HEAD` 中不应出现既有测试文件。
5. **是否偷偷放宽不变量**：`invariants.yaml` 的 diff 只允许新增/精确化，不允许把 `status: enforced` 改为 `accepted` 而不附 ADR。

## 6. 风险与后续

- `risk:status-coherence-db`：数据库层仍无约束。本 MR 以 service 过滤为执行点；加约束需要单独迁移与脏数据清理。
- `risk:duplicate-status-rule`：`reorder_stories` 仍保留独立检查，后续可复用 policy（需先补它的差分案例）。
- `risk:fixture-realism`：既有 service 测试的 fixture 不保证 FK 一致，因此 policy 不二次校验 mock 行；真实性由 DB 测试补足。
- 无性能回归预期：查询条数不变；policy 为纯 CPU 计算。

## 7. 提交规范

每个 commit 在 message 尾部引用制品 ID，例如：

```
refactor(stories): route update transitions through status policy

Refs: invariant:status.single-target, contract:story.update-transition
```

建议 squash 后保留 4 个逻辑提交：policy、service 接入、测试、文档/验证基线。

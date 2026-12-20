# Agent 输出审查清单（Code Review Checklist）

用途：审查本 MR 中由 Agent 生成/辅助生成的变更。每项都给出**本 MR 的实际结论**，不是空模板。

## A. 测试是否被削弱

- [x] 既有测试文件零修改：`git diff --stat 97e8d27...HEAD -- src/tests` 只显示新增文件。
- [x] 新增测试包含真实行为断言：差分矩阵断言 `accepted/rejection/status_written/order_target`，不是“不报错”。
- [x] 变异测试有效：6 个变异体全部被特定案例杀死（`matrix.log`），证明断言能区分对错实现。
- [x] 没有 `pytest.skip` / `xfail` 掩盖失败。
- [x] CI 中 `django_db` 测试已执行并跑绿：`pytest tests/stories` → `243 passed`（run 50641887072），结论来自 CI 日志而非本地声称。

## B. 是否“看似正确但违反不变量”

| 检查点 | 结论 | 证据 |
| --- | --- | --- |
| 换 workflow 后 `story.status.workflow_id == story.workflow_id` | 新增 API sweep 断言 | `test_status_api_contract.py::test_every_accepted_move_preserves_the_workflow_status_invariant` |
| 同状态更新是否偷偷重写 `order` | 矩阵 `same_status` + 变异体 | `validation/status_policy_matrix.py` |
| 同 workflow 更新是否被当成变更 | 矩阵 `same_workflow` + 变异体 | 同上 |
| 空 workflow 是否被接受 | 矩阵 + API 测试 400 | `workflow_without_statuses` |
| 同时传两个 id 是否被接受 | 矩阵 `both_ids` + API 422 | `test_update_story_422_unprocessable_both_workflow_and_status` |
| 是否新增序列化字段 | 未改 serializers；diff 可证 | `git diff --stat` |

## C. 本次实际发现的 Agent 问题（真实记录）

1. **过度防御导致兼容性破坏（高）**
   - Agent 第一版 policy 增加了 `STATUS_NOT_IN_WORKFLOW`、`WORKFLOW_NOT_IN_PROJECT` 和 landing-status 二次校验，理由是“更安全”。
   - 问题：既有 service 测试用 `f.build_workflow_status()`（随机 workflow）作为 repository 返回值，二次校验会让这些**未修改的既有测试**失败。
   - 发现方式：逐条阅读 `test_services.py` 的 mock 返回与 fixture 构造，而不是只看新测试是否绿。
   - 处理：删除二次校验与两个拒绝原因，明确“repository 过滤是信任边界”；记录 `risk:fixture-realism`。

2. **测试文件先被引用、后创建（中）**
   - policy 的 docstring 写了 `test_status_transition_contract.py`，但该文件当时不存在。
   - 发现方式：按 docstring 路径核对文件列表。
   - 处理：补建该文件；并在 MR 中把“文档引用必须可解析”列为审查项。

3. **自写 API 测试漏登录（中）**
   - 最后一个不变量 sweep 测试忘记 `client.login(project.created_by)`，在 CI 中会得到 403 而非 200/400。
   - 发现方式：逐测试检查前置条件，而不是只跑纯单测。
   - 处理：已补 login；并把“每个 django_db 测试都显式登录”写进清单。

4. **矩阵一度绕过了 SQL 过滤（中）**
   - 早期 `policy_update_outcome` 把未过滤的 foreign status 直接交给 policy，让 policy 的二次校验看起来“被覆盖”，但真实服务根本不会把这样的行传进来。
   - 发现方式：对照 service 的 `filters=` 与矩阵的解析逻辑。
   - 处理：矩阵先按 SQL 语义过滤，再调用 policy；删除 2 个不可达变异体。

## D. 结构化制品一致性

- [x] `python .tmp/validate_docs.py` -> `16/16 artifacts valid`（信封、ID、evidence、必填字段）。
- [x] 每条 `invariant:` 都有 enforcement、error、evidence。
- [x] 每个变更文件都能关联到 `contract:` / `invariant:` / `adr:` ID（见 MR 第 2 节）。
- [x] `invariants.yaml` 未被放宽；修订记录在 `docs/agent/api/REVISION-NOTES.md`。
- [x] `reorder_stories` 明确标为范围外，未顺手修改。

## E. 范围与提交卫生

- [x] diff 只含声明的文件；`.tmp/` 不进入提交（`.gitignore`）。
- [x] 无格式化 / import 排序 / 重命名等 drive-by 变更。
- [x] commit message 引用制品 ID。
- [x] 未引入新依赖（policy 只用 stdlib）。
- [x] 未修改数据库 schema 或迁移。

## F. 人工必须介入的判断（不委托 Agent）

1. 是否允许在数据库层增加 `status/workflow` 一致性约束——涉及迁移与脏数据，必须人类决策。
2. 是否把 `reorder_stories` 纳入同一次重构——会扩大 API 错误消息的影响面，需教师/团队确认。
3. 是否接受“repository 过滤即信任边界”这一不变量执行点——这是架构判断，不是机械变换。
4. 是否声称 DB 测试通过——本机无 PostgreSQL，结论由 CI 给出（run 50641887072，243 passed），本 MR 不把本地未跑过的测试写成绿色。

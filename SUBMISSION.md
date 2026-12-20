# 课程作业提交说明：基于结构化 Agent 工作流的“契约驱动重构”

> 本文件是作业交付入口。上游项目说明见 [`README.md`](README.md)。
>
> 作者：徐茄伟（302024514086）

Tenzu 后端（`BIRU-Scop/tenzu-back`，基线 `97e8d27`）的 Story 状态/工作流决策重构。核心不是“把代码写好看”，而是在**先有验证基线**的前提下，把隐式规则提取为可执行、可审查、可差分验证的契约。

- 分支：`refactor/story-status-policy`
- 靶点：Kanban/Story 状态转换（候选区域 2）
- 范围声明：[`REFACTOR-SCOPE.md`](REFACTOR-SCOPE.md)
- MR 描述：[`reports/MR-DESCRIPTION.md`](reports/MR-DESCRIPTION.md)
- 审查清单：[`reports/REVIEW-CHECKLIST.md`](reports/REVIEW-CHECKLIST.md)
- 反思报告：[`reports/reflections/徐茄伟-302024514086.md`](reports/reflections/徐茄伟-302024514086.md)

## 1. 交付物对照

| 作业要求 | 本仓库位置 | 状态 |
| --- | --- | --- |
| 交付物 1：REFACTOR-SCOPE.md（≤2 页） | `REFACTOR-SCOPE.md` | 完成 |
| 交付物 2：验证基线日志 + YAML 制品 diff | `validation/artifacts/`、`docs/agent/api/REVISION-NOTES.md` | 完成（DB 测试 CI 已跑绿） |
| 交付物 3：MR（代码 + YAML + 测试 + 说明） | 本分支 + `reports/MR-DESCRIPTION.md` | 已推送，PR #2，CI 243 passed |
| 反思报告（个人，1500–2000 字） | `reports/reflections/徐茄伟-302024514086.md` | 完成（约 2700 字，为保留证据略超） |
| 结构化制品（16 份 YAML） | `docs/agent/api/repo/` | 完成，16/16 schema valid |
| 先验证后重构 | `validation/` + 未修改的既有测试 | 完成 |

## 2. 重构做了什么

新增 `src/stories/stories/status_policy.py`：把“单目标判定 → 目标解析 → 接受/拒绝 → 落地状态与 order 意图”变成不依赖 Django 的纯函数。`create_story` 与 `_validate_and_process_values_to_update` 保留原有的 repository 查询、过滤条件、查询顺序、异常类型和错误消息，只把决策委托给 policy。

提取出的规则（均写入 `docs/agent/api/repo/invariants.yaml`）：

1. 一次请求只能指定 `status_id` 或 `workflow_id`（truthy 判定，保留空字符串哨兵）。
2. 状态必须属于 story 当前 workflow；workflow 必须属于 story 的 project。
3. 同状态、同 workflow 是 no-op：不重写 `status`/`order`。
4. 换 workflow 落到目标 `statuses[0]`，`order = DEFAULT_ORDER_OFFSET + latest`。
5. 目标 workflow 为空时返回 `WorkflowHasNotStatusesError`。
6. 持久化后必须满足 `story.status.workflow_id == story.workflow_id`（服务层保证，数据库暂无约束）。

## 3. 验证结果（可复现）

```text
pure pytest ......... 21 passed in 0.13s
differential ........ 21/21 cases match; 6/6 mutants killed
schema validation ... 16/16 artifacts valid
CI (GitHub Actions) . 243 passed (7 API + 5 service + 21 pure + legacy stories)
```

CI 结论（fork `Novaxplr/tenzu-back` PR #2，run `50641887072`，job `156263701996`）：`243 passed, 248 warnings in 10.74s`，在真实 PostgreSQL（postgres:17 服务）+ Node 22 上运行，覆盖 `pytest tests/stories`。

原始日志与 JSON 报告在 `validation/artifacts/`：

- `pure-pytest.log`
- `matrix.log`
- `structured-doc-validation.log`
- `status-policy-baseline.json`

复现命令见 [`validation/README.md`](validation/README.md)。

## 4. 目录结构

```text
REFACTOR-SCOPE.md                 范围声明
docs/agent/api/
  repo/*.yaml                     16 份结构化制品（pi 规范）
  REVISION-NOTES.md               侦察 → 修订的记录与 YAML diff 说明
src/stories/stories/status_policy.py          纯决策模块
src/stories/stories/services/__init__.py      服务接入（唯一修改的既有源码）
src/tests/stories/stories/
  test_status_policy.py           21 个纯单测
  test_status_transition_contract.py  5 个 service 契约测试
  test_status_api_contract.py     7 个 HTTP 契约/不变量测试（CI）
validation/
  reference_status_rules.py       冻结的 97e8d27 oracle
  status_policy_matrix.py         21 例差分 + 6 变异体
  pytest-pure.ini
  README.md
  artifacts/                      日志与报告
reports/
  MR-DESCRIPTION.md
  REVIEW-CHECKLIST.md
  reflections/徐茄伟-302024514086.md
```

## 5. 环境与诚实声明

本机（Windows，无 Docker/WSL）**无法运行** Tenzu 的完整测试套件：

- 没有 PostgreSQL 服务；`settings_test.py` 只配置 PostgreSQL，且代码使用 `ArrayField`、`DateTimeRangeField`、`SearchVector`，不能改用 SQLite。
- 没有 Docker，`INSTALL.md`/`task test` 的容器化路径不可用。
- 没有 `pi` CLI；npm 全局安装被沙箱拒绝。因此本仓库的 YAML 制品是**按 `pi-agent-codebase-workflows@0.6.1` 的 schema、目录布局与输出契约人工生成**，并用包内 JSON Schema 做了机器校验（16/16）。我们**没有**伪造 `/recon-*` 对话转录。
- 纯 Python 的 policy 测试与差分矩阵本地可跑；`django_db` 的 API/service 契约测试依赖 PostgreSQL，本地无法执行——因此给 fork 加了 `.github/workflows/tests.yml`，在 CI 里跑 `pytest tests/stories`，**结论已取得**：`243 passed`（见上）。

CI 工作流（`.github/workflows/tests.yml`）：

```yaml
on: [push, pull_request]        # 聚焦 refactor/story-status-policy
container: python:3.14-slim-trixie
services: postgres:17
steps:
  - setup-node@v4 (node 22)     # BlockNote 转换器需要 node
  - cd src/scripts && npm ci
  - pip install uv && uv pip sync --system devel.txt
  - pytest tests/stories -n 0
```

## 6. 关键设计决策

- **纯 policy + 冻结 oracle**：旧规则不是被“重写”，而是被冻结成参照实现；新实现必须在 21 个边界案例上逐项一致。
- **repository 过滤是信任边界**：不在 policy 里二次校验 mock 行，否则必须修改既有测试——这违反“行为保持”的硬约束。
- **变异测试**：6 个故意写错的实现必须被矩阵杀死，否则“21/21 通过”没有意义。
- **范围纪律**：`reorder_stories`、序列化器、模型/迁移、既有测试均未修改。

## 7. 已知限制 / 后续工作

- 数据库层没有 `status/workflow` 一致性约束（`risk:status-coherence-db`），需要单独迁移与脏数据清理。
- `reorder_stories` 仍保留独立的状态归属检查（`risk:duplicate-status-rule`）。
- 并发更新下的 FK 一致性、通知载荷没有自动化断言（`testing-strategy.yaml#coverage_gaps`）。
- DB 测试已在 CI 跑绿（243 passed），但 CI 结论依赖 fork 的 GitHub Actions；本地仍无法复跑，复现需走 CI 或自备 PostgreSQL。

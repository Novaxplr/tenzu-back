# 验证基线（Validation Baseline）

本目录是“先建立验证机制，再改代码”的落地物。所有结论都可由下列命令复现；日志与 JSON 报告一并提交。

## 1. 组成

| 文件 | 作用 |
| --- | --- |
| `reference_status_rules.py` | 从基线 `97e8d27` 逐行转写的**冻结 oracle**：输入同样的 Story/Workflow/Status，输出 status/order/异常类型与消息。它模拟 repository 的 SQL 过滤语义（跨 workflow 的状态在查询阶段即 `DoesNotExist`）。 |
| `status_policy_matrix.py` | 21 个案例的差分矩阵（18 个 update + 3 个 create），并把真实 `status_policy.py` 的源码复制后注入 6 个变异体，验证矩阵能杀死错误实现。 |
| `pytest-pure.ini` | 让纯单测可在没有 Django 的环境运行（`pythonpath = ../src`，关闭 cacheprovider）。 |
| `artifacts/status-policy-baseline.json` | 机器可读报告：git commit、policy sha256、逐案例对比、变异体判定。 |
| `artifacts/pure-pytest.log` | 21 个纯单测的原始输出。 |
| `artifacts/matrix.log` | 21/21 一致、6/6 变异体被杀死的原始输出。 |
| `artifacts/structured-doc-validation.log` | 16 份 YAML 对 pi schema 的校验结果。 |

## 2. 复现命令

在仓库根目录执行（Windows 示例使用课程环境的 venv；CI 中使用 `task test`）：

```powershell
# 1) 纯策略单测（无需 Django / PostgreSQL）
..\.venv\Scripts\python.exe -m pytest -c validation\pytest-pure.ini `
  --noconftest src\tests\stories\stories\test_status_policy.py -q
# 期望：21 passed

# 2) 差分 + 变异
..\.venv\Scripts\python.exe validation\status_policy_matrix.py
# 期望：21/21 cases match; 6/6 mutants killed

# 3) 结构化制品校验（需要 PyYAML + jsonschema）
D:\env\python\python.exe .tmp\validate_docs.py
# 期望：16/16 artifacts valid
```

`--noconftest` 是必需的：`src/tests/conftest.py` 在收集阶段就 import Django，而本机没有 Django。它不影响纯单测的有效性，因为这些测试只 import `stories.stories.status_policy`。

## 3. 覆盖的案例（21）

update：无变更、`status_id=""` 哨兵、`workflow_id=""` 哨兵、双空哨兵、同状态、同 workflow 内换状态、跨 workflow 状态、跨项目状态、未知状态、同 workflow、换 workflow、目标 workflow 无状态、跨项目 workflow、未知 workflow、同时传两个 id、两个 id 都指向非法目标、空状态 + workflow、状态 + 空 workflow。

create：workflow 内合法状态、其他 workflow 的状态、未知状态。

## 4. 变异体（必须全部被杀死）

| 变异体 | 模拟的错误实现 | 杀死它的案例 |
| --- | --- | --- |
| `legacy-sentinel-read-as-none` | 用 `is None` 判断，丢掉空字符串哨兵语义 | `empty_status_sentinel` |
| `both-ids-accepted` | 同时传两个 id 时不拒绝 | `both_ids` |
| `landing-status-is-last` | 换 workflow 落到最后一个状态 | `workflow_change` |
| `workflow-without-statuses-accepted` | 允许落到空 workflow | `workflow_without_statuses` |
| `same-workflow-treated-as-change` | 同 workflow 也重写 status/order | `same_workflow` |
| `same-status-treated-as-change` | 同状态也重写 status/order | `same_status` |

## 5. 本机限制与 CI 补齐

本机没有 Docker/PostgreSQL，`django_db` 测试无法执行。以下测试已写好但**只在 CI 有结论**，报告中不冒充“已通过”：

- `src/tests/stories/stories/test_status_transition_contract.py`（6 个，mock repository）
- `src/tests/stories/stories/test_status_api_contract.py`（7 个，真实 DB）
- 既有 `src/tests/stories/stories/test_services.py` 与 `test_api.py`（零修改回归）

CI 中执行：

```bash
task test
# 或聚焦：
pytest src/tests/stories -q
```

## 6. 结果解读

- `21/21 cases match` 说明新 policy 在决策层面与基线等价；`6/6 mutants killed` 说明这个矩阵不是“只检查不报错”的空测试（对应评分标准中的零覆盖扣分项）。
- 纯单测检查 policy API 的拒绝原因与写回意图；service/API 契约测试检查“查询过滤、异常消息、HTTP 错误体、FK 一致性”，二者互补。
- 未覆盖：并发更新下的 FK 一致性、通知载荷、reorder 的错误消息。这些缺口记录在 `docs/agent/api/repo/testing-strategy.yaml#coverage_gaps`。

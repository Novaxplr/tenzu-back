# 课程提交与复现说明

学生：徐茄伟，302024514086。GitHub：Novaxplr。

团队成员：____________________

本提交由 Codex 在用户授权的云端工作区执行。学生个人独立审阅、教师接受意见和未实际运行的集成检查不作虚构声明。

## 当前验证结果

| 检查 | 真实结果 | 原始证据 |
| --- | --- | --- |
| 原代码上的最终基线 | 41 passed | records/14-baseline-final.log |
| 重构后的同一测试 | 41 passed | records/17-refactor-contracts.log |
| 精确 HTTP 响应比较 | 22 组，状态码及完整 JSON 零差异 | records/18-response-equivalence.log |
| 保护与机械提取检查 | 测试/不变量字节未变，API 前缀 AST 未变，提取逻辑 AST 等价 | records/24-mechanical-review.log |
| 结构化 YAML | 15 个制品，Schema/引用/路径通过，有范围限制警告 | records/25-final-yaml-audit.log |
| 受控反例 | 两个故意故障均由弱断言放过、由强契约检出 | records/21-controlled-counterexamples.log |
| 原有认证集成测试 | 数据库初始化时连接失败 | records/12-existing-auth-baseline.log |
| Pi 包安装 | pi-agent-codebase-workflows 0.6.1 已安装 | records/setup/02-install-workflows.typescript |
| Pi CLI 调用 | 缺少模型凭据，未成功执行模型任务 | records/setup/05-pi-recon-attempt.typescript |
| 静态检查 | 核心规则与生产代码 import 排序通过；较宽规则失败及测试 import 排序警告保留 | records/19-scoped-lint.log、20-project-lint.log、22-core-lint.log、23-production-imports.log |

Pi 提示模板由当前 Codex 加载并按阶段执行，结构化输出是真实文件；不将此等同于 Pi CLI 的成功运行。没有开展同模型同输入的 Markdown/YAML 提示 A/B 实验。反例是故意注入临时副本的实验，不是真实团队失误。

## 环境

仓库 Dockerfile 指定 Python 3.14。实际测试使用 Python 3.14.10、Django 6.1.2、django-ninja 1.7.1、Pydantic 2.14.0、pytest 9.1.1。完整锁定依赖见原仓库 `buildrun/docker/tenzu/requirements/devel.txt`。云端另外安装 psycopg-binary 3.3.6 作为 PostgreSQL 驱动等价发行后端，测试时设置 `PSYCOPG_IMPL=binary`。没有改变原始依赖锁文件。

Linux 如需构建锁定的 C 扩展，应先安装 gcc、libpq-dev、libsasl2-dev 和 libldap2-dev。本次在非管理员工作区中解包构建头文件，保留完整失败与修复记录。官方 Docker/内部域名环境未启动；没有将 SQLite 或假数据库冒充 PostgreSQL。

## 运行命令

在项目根目录创建并激活 Python 3.14 虚拟环境后执行：

```bash
python -m pip install -r buildrun/docker/tenzu/requirements/devel.txt
python -m pip install -r course/requirements-tools.txt 'psycopg[binary]==3.3.6'
export PSYCOPG_IMPL=binary
bash course/scripts/run_tests.sh tests/auth/test_response_contracts.py
python course/scripts/validate_docs.py
python course/scripts/compare_responses.py course/records/before.jsonl course/records/after.jsonl
python course/scripts/review_equivalence.py
python course/scripts/counterexamples.py
ruff check --isolated --select E4,E7,E9,F src/auth/api/__init__.py src/auth/services/__init__.py src/tests/auth/test_response_contracts.py
ruff check --isolated --select I --config 'src=["src"]' src/auth/api/__init__.py src/auth/services/__init__.py
```

`review_equivalence.py` 需要 ZIP 内完整 Git 历史，或者从原始基线/补丁恢复的等价仓库。`counterexamples.py` 在临时目录复制 src、施加两个故意错误，原项目源文件与测试不受影响。

## 重新采集前后响应

ZIP 中已保留真实 before/after 语料。若要从头重复，先从 `7b64738e95ee4142b884acc1396a5a87bd381d6b` 创建一个独立 worktree，设置 `COURSE_RESPONSE_SNAPSHOT` 为新的空文件绝对路径，在该 worktree 跑同一测试；再在当前重构分支跑同一测试，输出到另一个新文件。不要覆写原始证据，也不要向既有语料重复追加。使用 compare_responses.py 逐字段比较。

## 集成测试与 GitHub

真实 PostgreSQL 环境准备好后，执行：

```bash
bash course/scripts/run_tests.sh tests/auth
```

GitHub Fork/PR 在本版材料生成时尚待网页登录。可先导入 `course-auth-response.bundle` 恢复所有本地提交，再将分支推送到本人 fork；`course/PR_BODY.md` 已准备完整 PR 描述。不要对上游 main 强制推送。本次原始主仓库保持在上游提交，重构位于 course/auth-response-contracts 分支。

## 交付物索引

- 项目根目录 `REFACTOR-SCOPE.md`：交付物1，范围与验证策略。
- `docs/agent/api/`：结构化约束、侦察与最终制品。
- `course/records/`：交付物2，真实基线、修订、日志、覆盖率、JUnit 和审查。
- `src/tests/auth/test_response_contracts.py`、两个生产文件、`PR_BODY.md`：交付物3的代码、测试和 PR 内容。
- 可编辑课程报告与反思草稿：完整 ZIP 的 reports 目录。反思草稿须由学生核对并独立修改，不可冒充已完成的个人独立作业。
- `course/evidence/`：实际网页截图与离线日志查看页；二者明确区分。

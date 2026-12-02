# REFACTOR-SCOPE

学生：徐茄伟　学号：302024514086　GitHub：Novaxplr

团队成员：____________________

## 区域与定位

选择“用户/认证模块的序列化层”。聚焦继续社交注册端点的响应转换，同时锁定认证配置输出作为相邻回归边界。上游基准为 `97e8d271e4787b156a30fd674a5b1052c57a1d7e`。

- `docs/agent/api/repo/repo-inventory.yaml`：`repo:auth-files`、`command:contracts`。
- `docs/agent/api/scopes/by-domain/auth-response/architecture.yaml`：`component:auth-api`、`component:auth-service`、`component:auth-schema`。
- 同目录 `contracts.yaml`：`contract:auth-config`、`contract:social-signup-response`。

## 修改与边界

把 `continue_signup_to_provider` 内的重定向 URL 查询解析、重复参数取值和结果 Schema 选择提取到 `auth.services.serialize_social_signup_response`。端点仅调用该转换器。补充精确输出契约测试与结构化约束。

不修改公开路径、状态码、响应字段、别名、空值、JWT 签发、权限、会话处理、数据库及迁移。`invariants.yaml` 的六条规则全部禁止放宽。服务层可使用已有 JWT Schema；不向认证序列化器引入依赖 ORM 的 JWT 模块。

## 验证策略

先在原始生产代码上执行新增测试并提交基线，再修改生产代码；前后使用同一测试文件，记录 SHA-256。通过真实 Django Ninja 进程内请求比较状态码和完整 JSON；仅替换 allauth 外部会话和注册处理边界，保留真实 Schema、路由、别名和异常处理。覆盖空 provider、字段白名单、未知秘密字段、null、重复查询参数、空参数、URL 解码、access 优先、404/424 和无效响应拒绝。

保存前后响应语料并逐字段比较；执行 JSON Schema、引用和路径校验、针对性覆盖率、lint 和只读代码审查；运行原有认证集成测试并如实保留环境失败。新增测试的通过不等同于生产 OAuth/数据库集成通过。

## 可核验性

所有时间为真实执行时间，不伪装成四周团队过程。当前 Codex 负责执行，学生与教师最终审阅尚待完成。Pi 包安装、CLI 凭据障碍和模板在 Codex 中的执行方式分别记录。

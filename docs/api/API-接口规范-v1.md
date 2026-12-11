# PaperLingo AI API 接口规范 v1

| 项目 | 内容 |
| --- | --- |
| 文档编号 | API-PaperLingo-001 |
| 版本 | v1.3 |
| 日期 | 2026-12-08 |
| 作者 | 项目架构设计师（Bot 02） |
| 状态 | 已批准（2026-12-08；负责人批准按默认假设推进）；v1.1 增补 CR-001/CR-004 接口与 Q3 单文件口径；v1.2 明确 CR-005 阶段/进度语义；v1.3 停用自动词汇提取（CR-006）；v1.4 增补任务补偿重投说明（2026-12-09，不改变响应字段） |
| 需求基线 | PRD 1.0（第 7、8、9、11、13、15、16、17、18 章）；需求基线与追踪矩阵 v1.6；CR-001~CR-006 需求交接（2026-12-08；CR-002/003/005/006 无接口路径变更） |
| 关联文档 | `ARCH-PaperLingo-总体架构-v1.md`、`DB-数据模型-v1.md`、`ADR-001-文档解析器选型-v1.md` |
| 基础路径 | `/api/v1` |
| 契约来源 | 本文件为设计基线；实现阶段由 FastAPI 生成 OpenAPI，二者不一致时以本文件为准并更新 |

> 本文件按 PRD 15 章补全请求、响应、错误码、鉴权、分页与幂等，并显式标注异步入口。
> **MVP 只实现 PRD 15.1–15.7；15.8（AI 理解）为 V1，本文只给契约草案。**

---

## 1. 总则

| 项 | 约定 |
| --- | --- |
| 传输 | HTTPS；JSON 请求/响应使用 `application/json; charset=utf-8`；上传使用 `multipart/form-data` |
| 版本 | URL 版本 `/api/v1`；破坏性变更升 `/api/v2` |
| ID | 统一 UUID 字符串，如 `"2f0c…"`；前端不得假设有序 |
| 时间 | ISO-8601 UTC，带时区，如 `"2026-12-08T09:30:00Z"` |
| 字段命名 | `snake_case` |
| 空值 | 可选字段缺失或 `null`；列表字段不返回 `null`，返回 `[]` |
| 请求 ID | 每个响应带 `X-Request-Id`；错误体中也返回，便于日志排查 |
| 大小限制 | PDF ≤50MB、≤500 页；DOCX ≤20MB；单次请求体上限 60MB（可配置，见 A2） |
| 时区/语言 | 服务端按 `target_language` 处理；MVP 仅接受 `zh-CN` |

---

## 2. 鉴权与权限

### 2.1 认证方式

- 采用 **JWT Bearer Token**：

```http
Authorization: Bearer <access_token>
```

- Token 载荷（建议）：`sub`（user_id）、`ver`（token_version）、`iat`、`exp`、`jti`。
- 默认有效期 24 小时（可配置）；不做刷新令牌（MVP）；到期重新登录。
- 每个请求校验：签名有效、未过期、`ver` 等于 `users.token_version`、用户 `is_active=true`。
- 登出：`POST /auth/logout` 使 `users.token_version + 1`，**所有已签发 Token 立即失效**（MVP 为“全员登出”语义，文档明确告知用户）。

### 2.2 双模式（对应待确认项 D2）

| 模式 | 行为 |
| --- | --- |
| `AUTH_MODE=jwt`（默认） | 注册/登录开启；所有业务接口必须携带 Token |
| `AUTH_MODE=single_user` | 部署脚本创建固定 owner；注册接口返回 `403 REGISTRATION_DISABLED`；无 Token 请求自动映射到 owner；前端跳过登录页 |

两种模式共用同一套 `user_id` 归属与权限校验；切换模式不需要改数据库结构。

### 2.3 权限模型

- MVP 只有一种角色：资源所有者。没有管理员后台接口。
- 所有论文、任务、块、术语、词汇、进度均按当前用户过滤：
  - 访问他人资源统一返回 **404**（避免暴露资源是否存在）。
- 系统术语（`owner_user_id IS NULL`）对所有用户可见、只读；用户可新增同名词覆盖（生效规则见 10.9）。
- 单用户模式下，owner 也通过 `user_id` 过滤，代码路径与多用户一致。

### 2.4 安全约束

- 密码最少 8 位、最多 128 位；服务端使用 Argon2id 哈希；不回显密码。
- 登录失败统一 `401 INVALID_CREDENTIALS`，不区分“邮箱不存在/密码错误”。
- 限流见第 7 章。
- 媒体资源访问（图片、原始文件）：支持 `Authorization: Bearer` 或服务端签发的**短期签名 URL**（`?st=<token>`，默认 15 分钟）。签名绑定“资源类型 + 资源 ID + 用户 ID + 用户 token_version + 过期时间”，不得跨资源复用；前端 `<img>` 与 PDF.js 直接使用响应中的签名 URL。过期后重新获取内容/详情刷新。签名参数不写日志。
- 不提供公开直链；媒体签名 URL 只对当前用户与指定资源有效。
- DeepSeek Key 不出现在任何请求/响应/日志中。

---

## 3. 通用响应与错误

### 3.1 成功响应

- 单资源：直接返回对象。
- 列表：返回分页对象（见第 4 章）。
- 创建：`201 Created` + `Location` 头。
- 异步入口：`202 Accepted` + `Location` 指向任务；响应体见第 6 章。
- 删除：`204 No Content`（幂等，见 5.3）。

### 3.2 错误响应格式

```json
{
  "error": {
    "code": "PAPER_NOT_FOUND",
    "message": "论文不存在或无权访问",
    "details": {},
    "request_id": "req_01J... "
  }
}
```

- `code`：机器可读、稳定；前端按 code 分支。
- `message`：中文、面向用户；不包含密钥、内部堆栈、全文。
- `details`：可选结构化信息（如已有 `paper_id`）。
- 异步任务的下游失败**不**使用 HTTP 错误表达，写在 `job.error` 中（见 6.4）。

### 3.3 错误码目录

| HTTP | code | 含义 | 客户端建议 |
| --- | --- | --- | --- |
| 400 | `VALIDATION_ERROR` | 参数缺失/格式错误 | 修正请求 |
| 400 | `URL_NOT_ALLOWED` | URL 协议/地址/端口不被允许 | 更换地址 |
| 400 | `INVALID_CURSOR` | 分页游标非法或过期 | 从第一页重取 |
| 401 | `UNAUTHORIZED` | 未携带 Token | 登录/跳转 |
| 401 | `INVALID_TOKEN` | Token 无效、被登出失效或用户禁用 | 重新登录 |
| 401 | `TOKEN_EXPIRED` | Token 过期 | 重新登录 |
| 401 | `INVALID_MEDIA_TOKEN` | 媒体签名 URL 无效、过期或与资源不匹配 | 重新获取内容/详情刷新 |
| 401 | `INVALID_CREDENTIALS` | 邮箱或密码错误 | 提示重试 |
| 403 | `FORBIDDEN` | 无权限执行该操作 | 停止 |
| 403 | `REGISTRATION_DISABLED` | 单用户模式关闭注册 | 提示 |
| 403 | `USER_DISABLED` | 账号被禁用 | 联系负责人 |
| 403 | `SYSTEM_TERM_READONLY` | 系统术语不可改 | 只能新增用户术语 |
| 404 | `PAPER_NOT_FOUND` | 论文不存在或不属于当前用户 | 返回列表 |
| 404 | `JOB_NOT_FOUND` | 任务不存在或不属于当前用户 | 重新触发 |
| 404 | `BLOCK_NOT_FOUND` | 块不存在或不属于当前用户 | 刷新内容 |
| 404 | `FIGURE_NOT_FOUND` | 图片不存在 | 刷新 |
| 404 | `SECTION_NOT_FOUND` | 章节不存在 | 刷新目录 |
| 404 | `GLOSSARY_TERM_NOT_FOUND` | 术语不存在 | 刷新 |
| 404 | `VOCABULARY_ITEM_NOT_FOUND` | 词汇条目不存在或不属于当前用户 | 刷新 |
| 404 | `SAVED_WORD_NOT_FOUND` | 收藏记录不存在 | 刷新词库 |
| 409 | `PAPER_DUPLICATE` | 重复文件或重复来源 URL | 打开已有论文 |
| 409 | `EMAIL_EXISTS` | 邮箱已注册 | 改用登录 |
| 409 | `TERM_EXISTS` | 当前用户术语已存在同名 | 修改已有术语 |
| 409 | `JOB_ACTIVE` | 已有冲突的活跃任务 | 轮询已有任务 |
| 409 | `JOB_NOT_RETRYABLE` | 任务状态不允许重试 | 走强制重跑接口 |
| 409 | `JOB_NOT_CANCELABLE` | 任务已结束 | 刷新状态 |
| 409 | `PAPER_NOT_PARSED` | 论文尚未解析成功 | 等待或先解析 |
| 409 | `PAPER_IMPORTING` | URL 导入尚未完成，原始文件未就绪 | 等待导入任务 |
| 409 | `PAPER_ALREADY_PARSED` | 已解析成功且未指定 force | 直接阅读或 force 重解析 |
| 409 | `BLOCK_ALREADY_TRANSLATED` | 该块已有有效译文 | 使用 retranslate |
| 409 | `BLOCK_NOT_TRANSLATABLE` | 公式/代码/参考文献/图片块不可译 | 不发起翻译 |
| 409 | `IDEMPOTENCY_KEY_REUSED` | 同一幂等键用于不同请求体 | 换 key 或复用原请求 |
| 409 | `IDEMPOTENCY_IN_PROGRESS` | 同一幂等键的请求仍在处理 | 稍后重试 |
| 410 | `FILE_GONE` | 原始文件已被清理/删除 | 提示不可下载 |
| 413 | `FILE_TOO_LARGE` | 文件或请求体超限 | 压缩/拆分 |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | 不支持的文件类型 | 上传 PDF/DOCX |
| 422 | `INVALID_FILE` | 文件损坏、加密、空文件、页数超限等 | 更换文件 |
| 422 | `WEAK_PASSWORD` | 密码长度不足 | 加长密码 |
| 422 | `INVALID_TITLE` | 论文显示名不合法：去首尾空白后不在 1–200 字符，或纯空白、含控制字符（CR-001） | 修改名称 |
| 422 | `INVALID_WORD` | 不是单个英文单词：含空格、数字、中文、标点或超长；短语不支持（CR-004） | 选择单个英文单词 |
| 429 | `RATE_LIMITED` | 触发限流 | 按 `Retry-After` 重试 |
| 500 | `INTERNAL_ERROR` | 服务端未预期错误 | 稍后重试/上报 |
| 503 | `SERVICE_UNAVAILABLE` | 数据库/Redis/存储不可用 | 稍后重试 |

> 面向用户的错误信息由前端根据 `code` 本地化；`message` 仅作兜底展示。

---

## 4. 分页、排序与过滤

### 4.1 游标分页（所有列表）

| 参数 | 说明 |
| --- | --- |
| `limit` | 默认 20，最大 100（内容接口默认 100、最大 200） |
| `cursor` | 不透明字符串；由服务端返回的 `next_cursor` 原样回传 |
| `q` | 可选搜索词，最长 200；论文按标题、词库按单词、术语按术语名（`ILIKE`） |

响应：

```json
{
  "items": [],
  "next_cursor": null,
  "has_more": false
}
```

- 排序稳定：默认 `created_at DESC, id DESC`；内容接口按 `order_index ASC`。
- 游标非法 → `400 INVALID_CURSOR`。
- MVP 不做服务端全文检索（PRD 11.4 的全文搜索范围见 A3）；`q` 仅为简单包含匹配。

### 4.2 过滤

| 接口 | 过滤参数 |
| --- | --- |
| 论文列表 | `status`（display_status）、`q` |
| 内容 | `section_id`、`block_types`（逗号分隔）、`include_translation` |
| 翻译列表 | `section_id`、`status` |
| 术语 | `scope=effective\|user\|global`、`category`、`q` |
| 词库 | `paper_id`、`difficulty`、`part_of_speech`、`learning_status`、`q` |
| 论文词汇 | `category`、`difficulty`、`q` |

---

## 5. 幂等

### 5.1 三层幂等（与 ARCH 7.2、DB 第 6 章一致）

| 层 | 机制 | 覆盖接口 |
| --- | --- | --- |
| 文件 | 同一用户未删除论文中 `file_sha256` 唯一 | 上传、URL 导入落盘 |
| 任务 | 同一论文同一阶段最多一个活跃任务（数据库部分唯一索引） | 解析、整篇翻译、单块翻译 |
| 请求 | `Idempotency-Key`（Redis，TTL 24h） | 上传、URL 导入、解析、翻译、重译、复习提交 |

### 5.2 `Idempotency-Key`

```http
Idempotency-Key: 3f1c8b0e-...
```

- 作用域：`user_id + method + path + key`。
- 同 key 同请求体：直接重放原响应，并带 `Idempotent-Replay: true`。
- 同 key 不同请求体：`409 IDEMPOTENCY_KEY_REUSED`。
- 同 key 仍在处理：`409 IDEMPOTENCY_IN_PROGRESS`（客户端退避后重试）。
- 未提供 key：仍受文件/任务级幂等保护。

### 5.3 自然幂等约定

| 操作 | 重复调用行为 |
| --- | --- |
| `POST /vocabulary` | 已收藏 → `200` 返回原收藏记录 |
| `DELETE /vocabulary/{id}` | 已删除/不存在（本人范围）→ `204` |
| `PUT /papers/{id}/progress` | Upsert，始终 `200` |
| `DELETE /papers/{id}` | 已软删 → `204` |
| `POST /papers/{id}/parse` | 已有活跃任务 → `200` 返回该任务（`deduplicated=true`） |
| `POST /papers/{id}/translate` | 同上 |
| `POST /blocks/{id}/translate` | 该块已有活跃任务 → `200` 返回该任务 |

### 5.4 任务补偿重投（2026-12-09 增补，不改变响应契约）

异步入口采用「先提交数据库任务记录，再入队」；队列（Redis）短暂不可用时两步不保证原子，任务可能停留在 `queued`。

- Worker 维护循环每 60s 扫描 `queued` 超过 45s 的任务并幂等重投；命中活跃任务的自然幂等分支（解析、整篇翻译、单块翻译）在返回 `200` 前也会对 `queued` 任务补投一次。重启后第一轮维护立即执行。
- 同一任务 10 分钟内最多补投一次；重复载荷由 `queued → running` 原子领取与「同一论文同一阶段最多一个活跃任务」唯一约束兜底，不会重复执行，也不会重复调用翻译模型。
- 成功路径的状态码、响应字段与 `deduplicated` 语义不变；若补投时队列仍不可用，按 `503 SERVICE_UNAVAILABLE` 返回（与上传/导入一致），任务记录保留在 `queued`，队列恢复后自动重投。

---

## 6. 异步任务模型

### 6.1 哪些是异步入口

| 接口 | 返回 |
| --- | --- |
| `POST /papers/upload` | `201`；文件已落盘；解析任务已入队（`auto_parse=true`）时附 `job` |
| `POST /papers/import-url` | `202`；URL 导入任务已入队 |
| `POST /papers/{id}/parse` | `202`（或 `200` 已有活跃任务） |
| `POST /papers/{id}/translate` | `202`（或 `200` 已有活跃任务） |
| `POST /blocks/{id}/translate` | `202` |
| `POST /blocks/{id}/retranslate` | `202` |
| `POST /jobs/{id}/retry` | `202` |
| `POST /jobs/{id}/cancel` | `202` |

阅读、列表、详情、术语、词库、进度均为同步接口。

### 6.2 任务引用对象 `JobRef`

```json
{
  "job_id": "8a1f...",
  "paper_id": "2f0c...",
  "job_type": "translate",
  "status": "queued",
  "status_url": "/api/v1/jobs/8a1f...",
  "deduplicated": false
}
```

- `deduplicated=true` 表示复用了已有活跃任务，不是新建。
- 响应头：`Location: /api/v1/jobs/{id}`，`Retry-After: 2`。

### 6.3 任务对象 `Job`

```json
{
  "id": "8a1f...",
  "paper_id": "2f0c...",
  "job_type": "translate",
  "status": "running",
  "stage": "translate",
  "progress": 42,
  "total_units": 120,
  "completed_units": 50,
  "failed_units": 1,
  "cancel_requested": false,
  "error": null,
  "retry_of_id": null,
  "result": null,
  "created_at": "2026-12-08T09:30:00Z",
  "started_at": "2026-12-08T09:30:02Z",
  "finished_at": null,
  "heartbeat_at": "2026-12-08T09:31:00Z"
}
```

- `status`：`queued` / `running` / `succeeded` / `failed` / `canceled`。
- `stage`：**任务子状态，不是页面步骤**；取值见实施契约 §5.14（url_import `validate/fetch/store`、parse `layout/normalize/persist`、translate `prepare/translate`、vocabulary `extract`）。术语准备是翻译任务的 `prepare` 子状态，不单列阶段。
- `progress`：0–100，当前任务进度；处理进度页的百分比必须以它为准，不得用 `paper.progress` 加权值或前端计数器替代（CR-005）。`succeeded` 为 100；`failed/canceled` 保留最后进度，不强制 100；前端遇到旧数据的 failed/canceled+100 时只显示失败/已取消，不显示百分比。
- 终态：`succeeded` / `failed` / `canceled`。
- `error`：`{"code": "...", "message": "..."}`，仅失败时非空。
- `result`：终态时返回阶段摘要（见 6.5）。
- 轮询建议：前 10 秒每 1 秒，之后每 3–5 秒，终态即停。

### 6.4 同步失败 vs 异步失败

- **同步拒绝**：参数错误、无权限、前置条件不满足（如未解析就翻译）→ 4xx，任务不会创建。
- **异步失败**：下载失败、解析失败、DeepSeek 超时/限流、JSON 非法等 → 任务 `failed`，HTTP 轮询仍为 `200`。
- 任务失败不影响原始文件与已完成译文（PRD 17.3、18）。

异步错误码（`job.error.code`）：

| code | 说明 |
| --- | --- |
| `URL_FETCH_FAILED` | 下载失败、超时、非白名单内容类型 |
| `URL_ACCESS_DENIED` | 目标需要登录/付费，或被目标站点拒绝（不尝试绕过） |
| `PAPER_DUPLICATE` | 下载后发现文件哈希已存在（`details.existing_paper_id`） |
| `PARSE_FAILED` | 解析器失败或输出为空 |
| `OCR_FAILED` | 扫描件 OCR 失败 |
| `PERSIST_FAILED` | 数据库/存储写入失败 |
| `DEEPSEEK_TIMEOUT` | 上游超时 |
| `DEEPSEEK_RATE_LIMITED` | 上游 429 |
| `DEEPSEEK_ERROR` | 上游其它错误 |
| `JSON_INVALID` | 模型输出不是合法 JSON 或字段缺失 |
| `PLACEHOLDER_MISSING` | 术语占位符丢失/重复，重试后仍失败 |
| `HEARTBEAT_TIMEOUT` | Worker 心跳超时，任务被回收 |
| `INTERNAL_ERROR` | 未归类错误 |

### 6.5 `result` 摘要

| `job_type` | `result` 示例 |
| --- | --- |
| `url_import` | `{"paper_id":"...","file_sha256":"...","file_mime":"application/pdf"}` |
| `parse` | `{"block_count":523,"section_count":14,"figure_count":9,"document_version":1}` |
| `translate` | `{"succeeded":498,"failed":4,"skipped":12,"glossary_version":"9f3a…"}` |
| `translate_block` | `{"block_id":"...","status":"succeeded"}` |
| `vocabulary` | `{"item_count":18}` |
| `cleanup` | `{"deleted_files":42,"deleted_rows":true}` |

### 6.6 进度权重（前端聚合展示）

| 阶段 | 权重 |
| --- | --- |
| 上传/导入 | 5% |
| 解析 | 35% |
| 翻译 | 50% |
| 词汇 | 10% |

单个任务 `progress` 恒为 0–100；论文详情中的 `progress.overall` 由服务端按最新任务状态加权计算。

### 6.7 取消语义

- 仅当任务 `status ∈ {queued, running}` 时可取消。
- `queued`：立即置 `canceled`。
- `running`：置 `cancel_requested=true`，Worker 在块/批次边界退出后置 `canceled`；已完成译文保留。
- 终态后再取消 → `409 JOB_NOT_CANCELABLE`。
- 解析器内部单页推理不可强杀；取消延迟以单个解析批次为上限（客户端如实展示“正在停止”）。

---

## 7. 限流（默认值，可配置）

| 接口组 | 限制 | 键 |
| --- | --- | --- |
| 登录 | 5 次/分钟 | IP |
| 注册 | 3 次/小时 | IP |
| 上传 | 20 次/小时、5 次/分钟 | user |
| URL 导入 | 10 次/小时 | user |
| 触发解析/翻译 | 20 次/小时 | user |
| 单块翻译/重译 | 60 次/小时 | user |
| 词库/复习读写 | 120 次/分钟 | user |
| AI（V1） | 30 次/分钟 | user |
| 全局默认 | 120 次/分钟 | user |

- 触发时返回 `429 RATE_LIMITED`，带 `Retry-After` 与 `X-RateLimit-*` 响应头。
- 具体阈值随 A2（容量目标）确认后冻结。

---

## 8. 通用数据结构

> 以下为各接口复用的对象；示例省略与 DB 无关的审计细节。

### 8.1 `User`

```json
{
  "id": "u_001",
  "email": "user@example.com",
  "display_name": "Reader",
  "settings": {"reading_mode": "bilingual", "font_size": 16},
  "created_at": "2026-12-08T09:00:00Z"
}
```

### 8.2 `PaperSummary`

```json
{
  "id": "p_001",
  "title": "注意力机制（精读）",
  "display_title": "注意力机制（精读）",
  "source_type": "pdf",
  "parse_status": "succeeded",
  "translation_status": "running",
  "vocabulary_status": "not_started",
  "display_status": "translating",
  "readable": true,
  "page_count": 15,
  "target_language": "zh-CN",
  "progress": {"overall": 42, "parse": 100, "translation": 35, "vocabulary": 0},
  "created_at": "2026-12-08T09:00:00Z",
  "updated_at": "2026-12-08T09:10:00Z"
}
```

- `title`：有效标题——`display_title` 非空取显示名，否则取解析标题；都为空为 `null`。
- `display_title`：用户显示名原文；未设置为 `null`（CR-001）。
- `display_status`：`importing` / `parsing` / `translating` / `ready` / `partial` / `failed`（CR-006 起不再返回 `vocabulary`）。
- `vocabulary_status` / `progress.vocabulary`：CR-006 起保留字段但未使用，新论文为 `not_started` / `0`，不参与 `overall` 与完成判定。
- `progress.overall` 仅由解析与翻译推导；翻译成功/部分成功即 `ready/partial`，不等待词汇提取。
- `readable=true` 表示解析成功，至少可读原文；不代表翻译完成。

### 8.3 `PaperDetail`

`PaperSummary` 全部字段，另加：

```json
{
  "parsed_title": "Attention Is All You Need",
  "authors": [{"name": "Ashish Vaswani", "affiliation": "Google Brain"}],
  "abstract": "The dominant sequence transduction models...",
  "keywords": ["attention", "transformer"],
  "doi": null,
  "arxiv_id": "1706.03762",
  "source_url": null,
  "original_filename": "attention.pdf",
  "file_size_bytes": 2215244,
  "file_mime": "application/pdf",
  "storage_ready": true,
  "file_url": "/api/v1/papers/p_001/file?st=<signed>",
  "document_version": 1,
  "latest_jobs": {
    "url_import": null,
    "parse": {"id": "j1", "status": "succeeded", "stage": "persist", "progress": 100,
              "error": null},
    "translate": {"id": "j2", "status": "running", "stage": "translate", "progress": 35,
                  "error": null},
    "vocabulary": null
  }
}
```

- `parsed_title`：解析标题（`papers.title`），只读，用于追溯与“恢复原始标题”；重命名不修改它（CR-001）。
- `latest_jobs`：各阶段最近一次任务摘要，按 `url_import` / `parse` / `translate` / `vocabulary` 分组，无任务为 `null`。
  - `url_import`（2026-12-09 新增，附加字段）：URL 导入任务摘要。用于失败后阅读页重试入口与原因展示，旧客户端可忽略。
  - `error`（2026-12-09 新增，附加字段）：`null` 或 `{"code": "...", "message": "..."}`；仅在该任务失败/取消时携带，供前端展示真实失败原因。
- `storage_ready=false` 时 `file_url=null`，客户端不应展示“查看原始文件”入口。

### 8.4 `Section`

```json
{
  "id": "s_003",
  "parent_id": null,
  "section_key": "3",
  "title": "Method",
  "level": 1,
  "order_index": 12,
  "page_start": 4,
  "page_end": 7,
  "first_block_id": "b_120"
}
```

### 8.5 `Block`

```json
{
  "id": "b_121",
  "section_id": "s_003",
  "page_number": 4,
  "order_index": 121,
  "block_type": "paragraph",
  "original_text": "The Transformer model is widely used in NLP tasks.",
  "translated_text": "Transformer 模型广泛应用于 NLP 任务。",
  "translation_status": "succeeded",
  "protected_terms": [
    {"original": "Transformer", "placeholder": "[TERM_0001]", "preserved": true, "spans": [{"start": 4, "end": 15}]},
    {"original": "NLP", "placeholder": "[TERM_0002]", "preserved": true, "spans": [{"start": 40, "end": 43}]}
  ],
  "bbox": {"x1": 72.0, "y1": 640.2, "x2": 523.1, "y2": 701.8, "unit": "pt", "origin": "bottom-left"},
  "table_data": null,
  "figure": null
}
```

- `translation_status`：`pending` / `translating` / `succeeded` / `failed` / `skipped` / `stale`。
- `protected_terms[].spans`：可选的原文字符偏移（左闭右开，基于 `original_text`），用于前端精确高亮；解析器未提供时前端按文本匹配兜底。
- `bbox` 对 DOCX/HTML 可能为 `null`。
- `figure`：仅 `block_type ∈ {figure, table}` 且存在图片资源时返回，结构见 8.6；`table` 块可能同时有 `table_data` 与页面裁剪图。
- 图注块的原文/译文也作为普通块返回；图注内容同时在 `figure.caption_*` 中出现，前端按 `caption_block_id` 去重。

### 8.6 `Figure`

```json
{
  "id": "f_007",
  "block_id": "b_130",
  "caption_block_id": "b_131",
  "url": "/api/v1/figures/f_007/file?st=<signed>",
  "mime_type": "image/png",
  "width": 1420,
  "height": 830,
  "fig_label": "Figure 1",
  "page_number": 4,
  "order_index": 130,
  "extraction_status": "extracted",
  "caption_original": "Figure 1. Architecture of the proposed framework.",
  "caption_translated": "图 1. 所提出框架的整体架构。",
  "fallback": {
    "page_number": 4,
    "pdf_url": "/api/v1/papers/p_001/file?st=<signed>"
  }
}
```

- `url` 为空表示 `unavailable`；前端显示占位与“查看原始页面”。
- `fallback.pdf_url` 指原始文件接口，前端用 PDF.js 跳到指定页。

### 8.7 `Job` 与 `JobRef`

见 6.2、6.3。

### 8.8 `TranslationEntry`

```json
{
  "block_id": "b_121",
  "order_index": 121,
  "status": "succeeded",
  "original_text": "The proposed model...",
  "translated_text": "所提出的模型……",
  "model": "deepseek-chat",
  "error_code": null,
  "updated_at": "2026-12-08T09:40:00Z"
}
```

- `status` 取块级翻译状态；失败块无当前译文时 `translated_text=null`，`error_code` 为最近一次失败原因。

### 8.9 `GlossaryTerm`

```json
{
  "id": "g_001",
  "term": "Transformer",
  "explanation": "基于自注意力机制的序列建模架构",
  "category": "model",
  "source": "user",
  "protection_mode": "protect",
  "case_sensitive": false,
  "scope": "user",
  "editable": true,
  "created_at": "2026-12-08T09:00:00Z",
  "updated_at": "2026-12-08T09:00:00Z"
}
```

- `scope`：`global` / `user`。
- `editable`：仅用户术语为 `true`。

### 8.10 `VocabularyItem`（论文词汇）

```json
{
  "id": "v_001",
  "paper_id": "p_001",
  "word": "significant",
  "phonetic": "/sɪɡˈnɪfɪkənt/",
  "part_of_speech": "adj.",
  "meaning_zh": "重要的；显著的",
  "context_meaning": "在本文中指实验结果具有统计显著性",
  "example_sentence": "The improvements are statistically significant.",
  "example_translation": "这些改进具有统计显著性。",
  "difficulty": "B2",
  "difficulty_source": "model_estimate",
  "category": "academic",
  "is_technical_term": false,
  "rank": 1,
  "source_block_id": "b_210",
  "collected": false,
  "saved_entry_id": null
}
```

- `difficulty_source=model_estimate` 时前端必须标注“由模型估计”（PRD 9.4）。

### 8.11 `VocabularyEntry`（个人词库条目）

```json
{
  "id": "uv_001",
  "vocabulary_item_id": "v_001",
  "paper_id": "p_001",
  "paper_title": "Attention Is All You Need",
  "word": "significant",
  "phonetic": "/sɪɡˈnɪfɪkənt/",
  "part_of_speech": "adj.",
  "meaning_zh": "重要的；显著的",
  "context_meaning": "在本文中指实验结果具有统计显著性",
  "example_sentence": "The improvements are statistically significant.",
  "example_translation": "这些改进具有统计显著性。",
  "difficulty": "B2",
  "difficulty_source": "model_estimate",
  "category": "academic",
  "is_technical_term": false,
  "learning_status": "reviewing",
  "interval_days": 3,
  "review_count": 2,
  "next_review_at": "2026-12-11T09:00:00Z",
  "collected_at": "2026-12-08T10:00:00Z"
}
```

### 8.12 `ReadingProgress`

```json
{
  "paper_id": "p_001",
  "current_block_id": "b_210",
  "current_section_id": "s_005",
  "percent": 37.5,
  "last_read_at": "2026-12-08T10:30:00Z"
}
```

无记录时返回默认值：`current_block_id=null`、`current_section_id=null`、`percent=0`、`last_read_at=null`。

---

## 9. 接口清单

> “异步”列标注是否入队；“幂等”列标注 Idempotency-Key 支持。★ 为 PRD 15 未列、但阅读/配置必需的补充接口。

| # | 方法 | 路径 | 作用 | 异步 | 幂等 | PRD |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | POST | `/auth/register` | 注册 | 否 | 邮箱唯一 | 15.1 |
| 2 | POST | `/auth/login` | 登录 | 否 | 否 | 15.1 |
| 3 | POST | `/auth/logout` | 退出 | 否 | 是（204） | 15.1 |
| 4 | GET | `/users/me` | 当前用户 | 否 | — | 15.1 |
| 5 | POST | `/papers/upload` | 上传文件 | **是**（解析） | 是 | 15.2 |
| 6 | POST | `/papers/import-url` | URL 导入 | **是** | 是 | 15.2 |
| 7 | GET | `/papers` | 论文列表 | 否 | — | 15.2 |
| 8 | GET | `/papers/{id}` | 论文详情 | 否 | — | 15.2 |
| 9 | DELETE | `/papers/{id}` | 删除论文 | 是（清理） | 是（204） | 15.2 |
| 10 ★ | GET | `/papers/{id}/file` | 原始文件流 | 否 | — | 6.3/11.2 回退 |
| 11 ★ | GET | `/figures/{id}/file` | 图片流 | 否 | — | 6.3 |
| 12 | POST | `/papers/{id}/parse` | 启动解析 | **是** | 是 | 15.3 |
| 13 | GET | `/jobs/{id}` | 任务状态 | 否（查询） | — | 15.3 |
| 14 | POST | `/jobs/{id}/retry` | 重试任务 | **是** | 是 | 15.3 |
| 15 | POST | `/jobs/{id}/cancel` | 取消任务 | **是** | 是 | 15.3 |
| 16 | GET | `/papers/{id}/content` | 结构化内容 | 否 | — | 15.4 |
| 17 | GET | `/papers/{id}/outline` | 目录 | 否 | — | 15.4 |
| 18 | GET | `/papers/{id}/figures` | 图片列表 | 否 | — | 15.4 |
| 19 | GET | `/papers/{id}/progress` | 阅读进度 | 否 | — | 15.4 |
| 20 | PUT | `/papers/{id}/progress` | 更新进度 | 否 | 是（upsert） | 15.4 |
| 21 | POST | `/papers/{id}/translate` | 启动翻译 | **是** | 是 | 15.5 |
| 22 | GET | `/papers/{id}/translations` | 获取译文 | 否 | — | 15.5 |
| 23 | POST | `/blocks/{id}/translate` | 单块翻译 | **是** | 是 | 15.5 |
| 24 | POST | `/blocks/{id}/retranslate` | 重新翻译 | **是** | 是 | 15.5 |
| 25 | GET | `/translations/jobs/{id}` | 翻译任务进度 | 否（查询） | — | 15.5 |
| 26 | GET | `/glossary` | 术语列表 | 否 | — | 15.6 |
| 27 | POST | `/glossary` | 新增术语 | 否 | 术语唯一 | 15.6 |
| 28 | PUT | `/glossary/{id}` | 修改术语 | 否 | 否 | 15.6 |
| 29 | DELETE | `/glossary/{id}` | 删除术语 | 否 | 是（204） | 15.6 |
| 30 | GET | `/vocabulary` | 个人词库 | 否 | — | 15.7 |
| 31 | POST | `/vocabulary` | 收藏单词 | 否 | 是 | 15.7 |
| 32 | DELETE | `/vocabulary/{id}` | 删除收藏 | 否 | 是（204） | 15.7 |
| 33 | GET | `/vocabulary/review` | 复习任务 | 否 | — | 15.7 |
| 34 | POST | `/vocabulary/review` | 提交复习 | 否 | 是 | 15.7 |
| 35 ★ | GET | `/papers/{id}/vocabulary` | 论文词汇列表（**CR-006 兼容保留，新论文为空，前端不再使用**） | 否 | — | 9.3/9.4 |
| 36 ★ | GET | `/meta` | 运行配置（认证模式等） | 否 | — | 12/15 |
| 37 ★ | GET | `/healthz` | 存活检查（根路径） | 否 | — | 17 |
| 38 ★ | GET | `/readyz` | 就绪检查（根路径） | 否 | — | 17 |
| 39 ★ | PATCH | `/papers/{id}` | 修改论文显示名（CR-001） | 否 | 是 | 15.2 |
| 40 ★ | POST | `/vocabulary/collect` | 任意单词加入个人词库（CR-004） | 否（释义同步尽力生成） | 是 | 9.5 |
| 41 ★ | GET | `/vocabulary/lookup` | 按论文+单词查条目/收藏（CR-004） | 否 | — | 9.5 |
| 42 ★ | POST | `/vocabulary/{entry_id}/define` | 重新生成单词释义（CR-004） | 否 | 是 | 9.5 |

> `POST /blocks/{id}/translate` 与 `POST /blocks/{id}/retranslate` 共用 `jobs.job_type='translate_block'`；区别仅在 API 前置条件：前者要求没有当前有效译文，后者强制产生新尝试。

---

## 10. 接口详情

### 10.1 用户模块

#### 10.1.1 `POST /api/v1/auth/register`

- 鉴权：无；`AUTH_MODE=single_user` 时禁用。
- 请求体：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `email` | string | 是 | 邮箱，服务端做小写唯一 |
| `password` | string | 是 | 8–128 位 |
| `display_name` | string | 否 | 最长 64 |

```json
{"email": "user@example.com", "password": "********", "display_name": "Reader"}
```

- `201`：`User`
- 错误：`403 REGISTRATION_DISABLED`、`409 EMAIL_EXISTS`、`422 WEAK_PASSWORD`、`422 VALIDATION_ERROR`、`429 RATE_LIMITED`

#### 10.1.2 `POST /api/v1/auth/login`

- 鉴权：无。
- 请求：`{"email":"user@example.com","password":"********"}`
- `200`：

```json
{
  "access_token": "eyJ...",
  "token_type": "bearer",
  "expires_in": 86400,
  "user": {"id": "u_001", "email": "user@example.com", "display_name": "Reader"}
}
```

- 错误：`401 INVALID_CREDENTIALS`、`403 USER_DISABLED`、`429 RATE_LIMITED`
- 说明：单用户模式下本接口仍可存在，但前端不使用；若 owner 未设置密码则返回 `401`。

#### 10.1.3 `POST /api/v1/auth/logout`

- 鉴权：JWT（单用户模式也接受 owner 上下文）。
- 请求体：无。
- `204`。
- 效果：`token_version + 1`，所有旧 Token 失效（MVP 语义）。
- 错误：`401 UNAUTHORIZED`

#### 10.1.4 `GET /api/v1/users/me`

- 鉴权：JWT；单用户模式可无 Token。
- `200`：`User`
- 错误：`401`

---

### 10.2 论文导入

#### 10.2.1 `POST /api/v1/papers/upload`

- 鉴权：JWT。
- 异步：文件同步落盘；解析任务异步入队。
- 幂等：支持 `Idempotency-Key`；另有文件哈希唯一。
- Content-Type：`multipart/form-data`

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `file` | file | 是 | PDF 或 DOCX（**单个文件**；Q3：不批量、不并发） |
| `target_language` | string | 否 | 默认 `zh-CN`；MVP 仅接受该值 |
| `auto_parse` | bool | 否 | 默认 `true`；`false` 时只保存文件，不创建解析任务 |
| `title` | string | 否 | 用户显示名，写入 `display_title`（CR-001）；不覆盖解析标题 |

- `201`：

```json
{
  "paper": { "id": "p_001", "display_status": "parsing", "...": "PaperSummary" },
  "job": {
    "job_id": "j_001", "paper_id": "p_001", "job_type": "parse",
    "status": "queued", "status_url": "/api/v1/jobs/j_001", "deduplicated": false
  },
  "deduplicated": false
}
```

- `auto_parse=false` 时 `job=null`、`paper.parse_status="not_started"`。
- 校验与错误：
  - 空文件、损坏 PDF/DOCX、加密文件、页数超限 → `422 INVALID_FILE`
  - 非 PDF/DOCX → `415 UNSUPPORTED_MEDIA_TYPE`
  - 超大小 → `413 FILE_TOO_LARGE`
  - 同用户同 `sha256` 已存在 → `409 PAPER_DUPLICATE`，`details: {"existing_paper_id": "...", "title": "..."}`
  - 单用户/多用户权限错误 → `401`/`403`
- 说明：文件校验以魔术字节为准，扩展名与 MIME 仅作辅助；存储键由服务端生成。
- Q3 单文件口径：一次请求只接受一个 `file`；多文件请求 `400 VALIDATION_ERROR`；前端不提供批量选择、多文件拖拽或并发上传队列；不承诺多篇并行处理。任务模型仍允许一个 Paper 有多个 Job（阶段/重试/单块/清理）。

#### 10.2.2 `POST /api/v1/papers/import-url`

- 鉴权：JWT。
- 异步：**是**（下载 + 落盘 + 自动解析）。
- 幂等：支持 `Idempotency-Key`；同用户相同 `source_url` 的未删除论文 → `409 PAPER_DUPLICATE`。
- 请求：

```json
{"url": "https://arxiv.org/pdf/1706.03762", "target_language": "zh-CN", "auto_parse": true}
```

- `202`：

```json
{
  "paper": {"id": "p_002", "display_status": "importing", "source_url": "https://arxiv.org/pdf/1706.03762", "...": "PaperSummary"},
  "job": {"job_id": "j_002", "paper_id": "p_002", "job_type": "url_import", "status": "queued", "status_url": "/api/v1/jobs/j_002", "deduplicated": false}
}
```

- 同步拒绝（URL 安全预检失败）：`400 URL_NOT_ALLOWED`，包括：
  - 非 `http/https`；带用户信息；端口不在 80/443；
  - 解析到回环/私网/链路本地/组播/云元数据地址；
  - 明显的内网域名。
- 异步失败（任务 `failed`）：`URL_FETCH_FAILED`、`URL_ACCESS_DENIED`、`PAPER_DUPLICATE`（落盘后哈希重复）。
- 说明：
  - 支持 arXiv PDF/abs 页面、DOI、公开直接 PDF、可公开访问的论文 HTML；不支持绕过登录/付费墙。
  - HTML 页面交给 Docling 的 HTML 解析能力；若页面无可用正文或 PDF 链接，任务失败并提示上传本地文件。
  - 重定向最多 3 次，每次复检目标地址；超时与大小限制见第 1 章。
- 错误：`400 URL_NOT_ALLOWED`、`409 PAPER_DUPLICATE`、`422 VALIDATION_ERROR`、`429 RATE_LIMITED`

#### 10.2.3 `GET /api/v1/papers`

- 鉴权：JWT。
- Query：`limit`、`cursor`、`q`、`status`（display_status）。
- `200`：分页 `PaperSummary`，按 `created_at DESC`。
- 说明：不返回已软删除论文。

#### 10.2.4 `GET /api/v1/papers/{id}`

- 鉴权：JWT；资源归属校验。
- `200`：`PaperDetail`（含 `latest_jobs` 摘要与总体进度）。
- 错误：`404 PAPER_NOT_FOUND`

#### 10.2.5 ★ `PATCH /api/v1/papers/{id}`（修改显示名，CR-001）

- 鉴权：JWT；资源归属校验（非本人返回 404）。
- 请求：

```json
{"display_title": "注意力机制（精读）"}
```

- `display_title`：字符串或 `null`。`null` 表示清除别名、回退解析标题。
- 规范化：去首尾空白；去空白后长度 1–200 字符；禁止纯空白与 Unicode 控制字符（Cc）。
- `200`：`PaperSummary`（`title`=有效标题，`display_title`=别名原文）。
- 错误：`404 PAPER_NOT_FOUND`、`422 INVALID_TITLE`、`400 VALIDATION_ERROR`（请求体结构错误）
- 说明：只更新 `display_title` 与 `updated_at`；不触碰解析标题、`document_version`、三阶段状态、译文、词汇、进度；处理中/失败/可阅读三种状态均可改名；同一用户允许重名。

#### 10.2.6 `DELETE /api/v1/papers/{id}`

- 鉴权：JWT。
- `204`：论文立即对用户不可见；后台 `cleanup` 任务删除文件并硬删数据。
- 幂等：本人已删除论文再次删除 → `204`。
- 错误：`404 PAPER_NOT_FOUND`（非本人资源同样返回 404）
- 说明：不提供“恢复”接口（MVP）。

#### 10.2.7 ★ `GET /api/v1/papers/{id}/file`

- 鉴权：`Authorization: Bearer`（程序调用）或 `?st=<signed>` 短期签名（前端 `<img>`/PDF.js）；均校验资源归属。
- 用途：PDF.js 原页预览、图片提取失败回退、DOCX 下载。
- Query：`st`（签名，可选）；`download=1` 强制附件下载；默认 PDF `inline`、DOCX `attachment`。
- `200`/`206`：文件流；支持 `Range`；`Content-Type` 按文件真实类型；`ETag` 为 sha256。
- 错误：`401 INVALID_MEDIA_TOKEN`、`404 PAPER_NOT_FOUND`、`410 FILE_GONE`。
- 说明：不提供公开直链；Nginx 不缓存私有文件；签名 URL 默认 15 分钟有效，过期后重新获取内容/详情。

#### 10.2.8 ★ `GET /api/v1/figures/{id}/file`

- 鉴权：`Authorization: Bearer` 或 `?st=<signed>` 短期签名；通过图片所属论文校验归属。
- Query：`st`（签名，可选）。
- `200`：图片流；`Cache-Control: private, max-age=86400`；`ETag` 为图片 sha256。
- 错误：`401 INVALID_MEDIA_TOKEN`、`404 FIGURE_NOT_FOUND`、`410 FILE_GONE`（`unavailable` 状态返回 404）。

---

### 10.3 解析与任务

#### 10.3.1 `POST /api/v1/papers/{id}/parse`

- 鉴权：JWT。
- 异步：**是**。
- 幂等：支持 `Idempotency-Key`；已有活跃解析任务 → `200` + `JobRef(deduplicated=true)`。
- 请求：

```json
{"force": false}
```

- 行为：
  - 原始文件缺失（URL 导入未完成）→ `409 PAPER_IMPORTING`（details 说明导入任务仍在进行）；
  - `parse_status=succeeded` 且 `force=false` → `409 PAPER_ALREADY_PARSED`；
  - `force=true` → 重新解析：`document_version + 1`，旧块/图片/译文整体替换（历史翻译片段随旧块级联删除）；**必须在前端二次确认**，因为会丢弃旧译文。块 ID 会重新生成，阅读进度的 `current_block_id` 置空（百分比保留）。
- `202`：`JobRef`（`job_type=parse`）
- 错误：`404 PAPER_NOT_FOUND`、`409 PAPER_ALREADY_PARSED`、`429 RATE_LIMITED`

#### 10.3.2 `GET /api/v1/jobs/{id}`

- 鉴权：JWT；任务归属校验。
- `200`：`Job`（含 `result`）。
- 错误：`404 JOB_NOT_FOUND`
- 缓存：响应带 `ETag`；轮询可带 `If-None-Match`，状态未变化时返回 `304`（无响应体）。
- 说明：所有任务类型通用；`GET /translations/jobs/{id}` 是本接口的翻译专用别名。

#### 10.3.3 `POST /api/v1/jobs/{id}/retry`

- 鉴权：JWT。
- 异步：**是**；创建新任务（`retry_of_id` 指向原任务）。
- 条件：原任务 `failed` 或 `canceled`；否则 `409 JOB_NOT_RETRYABLE`。
- 结果：`202` `JobRef`；若该阶段已有活跃任务 → `409 JOB_ACTIVE`。
- 错误：`404 JOB_NOT_FOUND`、`409 JOB_NOT_RETRYABLE`、`409 JOB_ACTIVE`、`429 RATE_LIMITED`
- 说明：重试从阶段起点开始，已成功的块/译文通过缓存跳过，不重复计费。

#### 10.3.4 `POST /api/v1/jobs/{id}/cancel`

- 鉴权：JWT。
- 异步：**是**（协作式取消）。
- 行为：
  - `queued` → 立即 `canceled`，响应 `202`，`Job.status="canceled"`；
  - `running` → `cancel_requested=true`，状态仍 `running`，Worker 边界退出后变 `canceled`；
  - 终态 → `409 JOB_NOT_CANCELABLE`。
- `202`：`Job`
- 错误：`404 JOB_NOT_FOUND`、`409 JOB_NOT_CANCELABLE`

---

### 10.4 阅读模块

#### 10.4.1 `GET /api/v1/papers/{id}/content`

- 鉴权：JWT。
- 同步。
- Query：

| 参数 | 说明 |
| --- | --- |
| `section_id` | 可选；只取某章节（懒加载） |
| `cursor` | 上次响应的 `next_cursor`（基于 `order_index`） |
| `limit` | 默认 100，最大 200 |
| `include_translation` | 默认 `true`；`false` 时 `translated_text` 恒为 `null` |
| `block_types` | 可选，逗号分隔，如 `paragraph,caption,figure` |

- 前置：`parse_status=succeeded`；否则 `409 PAPER_NOT_PARSED`。
- `200`：

```json
{
  "paper_id": "p_001",
  "document_version": 1,
  "items": [
    {"id": "b_120", "order_index": 120, "block_type": "paragraph", "original_text": "...", "translated_text": "...", "translation_status": "succeeded", "...": "..."},
    {"id": "b_130", "order_index": 130, "block_type": "figure", "original_text": null, "translated_text": null, "translation_status": "skipped", "figure": {"id": "f_007", "url": "/api/v1/figures/f_007/file", "caption_block_id": "b_131", "extraction_status": "extracted", "...": "..."}},
    {"id": "b_131", "order_index": 131, "block_type": "caption", "original_text": "Figure 1. ...", "translated_text": "图 1. ……", "translation_status": "succeeded", "...": "..."}
  ],
  "next_cursor": "MTMx",
  "has_more": true,
  "meta": {"section_id": "s_003", "block_count": 42}
}
```

- 排序：`order_index ASC`；翻译状态实时反映。
- `block_id` 仅在当前 `document_version` 内稳定；强制重解析会生成新 ID，前端不得跨版本持久化块 ID（进度以当前版本解析结果为准）。
- 缓存：响应带 `ETag: W/"p_001-1"`；客户端可带 `If-None-Match` 获取 `304`。
- 错误：`404 PAPER_NOT_FOUND`、`409 PAPER_NOT_PARSED`、`400 INVALID_CURSOR`
- 说明：图片块与图注块均返回；前端按 `figure.caption_block_id` 去重渲染（见 ARCH 6.4）。

#### 10.4.2 `GET /api/v1/papers/{id}/outline`

- 鉴权：JWT；需解析成功。
- `200`：`{"paper_id":"p_001","sections":[Section...]}`，按 `order_index`；含 `first_block_id` 供跳转。
- 错误：`404 PAPER_NOT_FOUND`、`409 PAPER_NOT_PARSED`

#### 10.4.3 `GET /api/v1/papers/{id}/figures`

- 鉴权：JWT；需解析成功。
- Query：`limit`（默认 100，最大 200）、`cursor`。
- `200`：分页 `Figure`；包含 `unavailable` 项（`url=null`）。
- 错误：`404 PAPER_NOT_FOUND`、`409 PAPER_NOT_PARSED`

#### 10.4.4 `GET /api/v1/papers/{id}/progress`

- 鉴权：JWT。
- `200`：`ReadingProgress`；无记录返回默认值。
- 错误：`404 PAPER_NOT_FOUND`

#### 10.4.5 `PUT /api/v1/papers/{id}/progress`

- 鉴权：JWT；幂等 Upsert。
- 请求：

```json
{"current_block_id": "b_210", "current_section_id": "s_005", "percent": 37.5}
```

- 至少提供一个字段；`current_block_id` / `current_section_id` 必须属于该论文，否则 `400 VALIDATION_ERROR`。
- `200`：`ReadingProgress`；`last_read_at` 更新为服务端当前时间。
- 错误：`404 PAPER_NOT_FOUND`、`400 VALIDATION_ERROR`

---

### 10.5 翻译模块

#### 10.5.1 `POST /api/v1/papers/{id}/translate`

- 鉴权：JWT。
- 异步：**是**。
- 幂等：支持 `Idempotency-Key`；活跃翻译任务 → `200` `JobRef(deduplicated=true)`。
- 前置：`parse_status=succeeded`，否则 `409 PAPER_NOT_PARSED`。
- 请求：

```json
{"force": false}
```

- 行为：
  - `force=false`：只翻译 `pending/failed/stale` 且可译的块；已有当前有效译文的块跳过（缓存）；
  - `force=true`：把所有可译块标记 `stale` 并重新翻译（保留历史片段，当前译文仍可读，直到新译文成功替换）。
- `202`：`JobRef`（`job_type=translate`）
- 错误：`404 PAPER_NOT_FOUND`、`409 PAPER_NOT_PARSED`、`429 RATE_LIMITED`
- 完成后：翻译成功/部分成功即论文 `ready/partial`、可读；**CR-006 起不再自动创建 `vocabulary` 任务**，不等待词汇提取。

#### 10.5.2 `GET /api/v1/papers/{id}/translations`

- 鉴权：JWT。
- Query：`limit`、`cursor`（块 `order_index`）、`section_id`、`status`。
- `200`：分页 `TranslationEntry`；按 `order_index`。
- 说明：返回块级视图（含失败/跳过块），不是仅成功片段；适合阅读页增量刷新与问题排查。
- 错误：`404 PAPER_NOT_FOUND`

#### 10.5.3 `POST /api/v1/blocks/{id}/translate`

- 鉴权：JWT（通过 block → paper 校验归属）。
- 异步：**是**；`job_type=translate_block`。
- 条件：
  - 块类型可译（非 `formula`/`code`/`reference`/`figure`），否则 `409 BLOCK_NOT_TRANSLATABLE`；
  - 该块无当前有效译文，否则 `409 BLOCK_ALREADY_TRANSLATED`（改用 retranslate）；
  - 该块已有活跃任务 → `200` `JobRef(deduplicated=true)`；
  - 整篇翻译任务活跃 → `409 JOB_ACTIVE`（避免并发写冲突）。
- `202`：`JobRef`
- 错误：`404 BLOCK_NOT_FOUND`、`409 BLOCK_NOT_TRANSLATABLE`、`409 BLOCK_ALREADY_TRANSLATED`、`409 JOB_ACTIVE`、`429 RATE_LIMITED`

#### 10.5.4 `POST /api/v1/blocks/{id}/retranslate`

- 鉴权：JWT。
- 异步：**是**；共用 `job_type=translate_block`。
- 行为：强制新翻译尝试；成功后替换当前译文，历史片段保留。
- 条件：可译块；无活跃单块任务（有则 `200` 复用）；无活跃整篇翻译任务（有则 `409 JOB_ACTIVE`）。
- `202`：`JobRef`
- 错误：`404 BLOCK_NOT_FOUND`、`409 BLOCK_NOT_TRANSLATABLE`、`409 JOB_ACTIVE`、`429 RATE_LIMITED`

#### 10.5.5 `GET /api/v1/translations/jobs/{id}`

- 鉴权：JWT。
- 作用：PRD 15.5 的翻译任务进度别名；等价 `GET /api/v1/jobs/{id}`。
- 约束：仅接受 `job_type ∈ {translate, translate_block}` 且属于本人论文；否则 `404 JOB_NOT_FOUND`。
- `200`：`Job`
- 错误：`404 JOB_NOT_FOUND`

---

### 10.6 术语模块

#### 10.6.1 `GET /api/v1/glossary`

- 鉴权：JWT。
- Query：`limit`、`cursor`、`q`、`category`、`scope`（默认 `effective`）。
- `scope` 语义：
  - `global`：只看系统术语；
  - `user`：只看当前用户术语；
  - `effective`：两者合并，同一 `normalized_term` 用户术语覆盖系统术语（返回用户行）。
- `200`：分页 `GlossaryTerm`
- 错误：`401`

#### 10.6.2 `POST /api/v1/glossary`

- 鉴权：JWT。
- 请求：

```json
{"term": "Transformer", "explanation": "基于自注意力机制的序列建模架构", "category": "model", "protection_mode": "protect", "case_sensitive": false}
```

- `201`：`GlossaryTerm`（`scope=user`, `editable=true`）。
- 错误：`409 TERM_EXISTS`（当前用户已有同名）、`422 VALIDATION_ERROR`。
- 说明：允许与系统术语同名（用户覆盖）；`normalized_term` 由服务端生成。

#### 10.6.3 `PUT /api/v1/glossary/{id}`

- 鉴权：JWT。
- 请求：上述字段的任意子集（`term` 变更会重新计算 `normalized_term` 并做唯一校验）。
- `200`：`GlossaryTerm`
- 错误：`404 GLOSSARY_TERM_NOT_FOUND`（非本人）、`403 SYSTEM_TERM_READONLY`、`409 TERM_EXISTS`、`422 VALIDATION_ERROR`

#### 10.6.4 `DELETE /api/v1/glossary/{id}`

- 鉴权：JWT。
- `204`；本人已删除 → `204`。
- 错误：`404 GLOSSARY_TERM_NOT_FOUND`（非本人）、`403 SYSTEM_TERM_READONLY`
- 说明：术语删除后，之后的翻译任务使用新术语表指纹；已有译文保持原样（除非触发重译）。

---

### 10.7 词汇模块

#### 10.7.1 `GET /api/v1/vocabulary`（个人词库）

- 鉴权：JWT。
- Query：`limit`、`cursor`、`q`、`paper_id`、`difficulty`、`part_of_speech`、`learning_status`。
- `200`：分页 `VocabularyEntry`，按收藏时间倒序。
- 范围（CR-006）：个人词库由 `user_vocabulary` 收藏记录决定（收藏即手动行为），**不按 `vocabulary_items.source` 过滤**；未被收藏的旧 `extracted` 词不出现；旧提取词被用户收藏后正常出现。
- 错误：`401`

#### 10.7.2 `POST /api/v1/vocabulary`（收藏）

- 鉴权：JWT。
- 请求：`{"vocabulary_item_id": "v_001"}`
- 行为：校验该词汇所属论文属于当前用户；创建 `user_vocabulary`。
- `201`：`VocabularyEntry`；已收藏 → `200` 返回原记录（幂等）。
- 错误：`404 VOCABULARY_ITEM_NOT_FOUND`、`422 VALIDATION_ERROR`
- 说明：本接口用于已存在的 `vocabulary_items`（提取词）按 ID 收藏；阅读页对任意单词使用 10.7.7 `POST /vocabulary/collect`（CR-004）。

#### 10.7.3 `DELETE /api/v1/vocabulary/{id}`

- 鉴权：JWT。
- 路径 `id`：个人词库记录 ID（`user_vocabulary.id`），不是论文词汇 ID。
- `204`；本人不存在/已删除 → `204`。
- 错误：`404 SAVED_WORD_NOT_FOUND`（非本人资源；本人不存在的重复删除按幂等返回 204）

#### 10.7.4 `GET /api/v1/vocabulary/review`

- 鉴权：JWT。
- Query：`limit`（默认 20，最大 100）。
- 规则：返回已收藏且到期的词汇：`next_review_at <= now()`，或 `next_review_at IS NULL AND learning_status IN ('new','learning')`。
- `200`：

```json
{"items": [{"vocabulary_entry": {"...": "VocabularyEntry"}, "due_since": "2026-12-08T09:00:00Z"}]}
```

- 错误：`401`

#### 10.7.5 `POST /api/v1/vocabulary/review`

- 鉴权：JWT；支持 `Idempotency-Key`。
- 请求：

```json
{"vocabulary_item_id": "v_001", "result": "known"}
```

- `result`：`unknown` / `fuzzy` / `known`。
- 行为：写 `vocabulary_reviews`，更新 `user_vocabulary` 的间隔、次数、下次复习时间。
- `201`：

```json
{"review_id": "r_001", "vocabulary_item_id": "v_001", "result": "known", "interval_days": 6, "next_review_at": "2026-12-14T09:00:00Z", "learning_status": "reviewing"}
```

- 错误：`404 VOCABULARY_ITEM_NOT_FOUND`（未收藏或不属于本人）、`422 VALIDATION_ERROR`
- 说明：间隔算法为 MVP 简单规则（见 DB 5.10），后续可换 FSRS，不影响本契约。

#### 10.7.6 ★ `GET /api/v1/papers/{id}/vocabulary`

- 鉴权：JWT；需解析成功（翻译非必需）。
- Query：`limit`、`cursor`、`q`、`category`、`difficulty`。
- `200`：分页 `VocabularyItem`（含 `collected` / `saved_entry_id`），按 `rank` 升序。
- 用途：阅读页右侧“重点词汇”面板与划词卡片查询已提取词。
- 错误：`404 PAPER_NOT_FOUND`、`409 PAPER_NOT_PARSED`
- 范围说明（CR-004/CR-006）：本接口只返回 `source='extracted'` 且 `rank IS NOT NULL` 的旧提取词；**CR-006 起自动提取停用，新论文返回空，前端不再调用**。任意单词的查询用 10.7.8 `GET /vocabulary/lookup`；收藏用 10.7.7；P3 已关闭。

#### 10.7.7 ★ `POST /api/v1/vocabulary/collect`（任意单词加入词库，CR-004）

- 鉴权：JWT；论文归属校验。
- 请求：

```json
{"paper_id": "p_001", "word": "contribution", "block_id": "b_012", "context_sentence": "The main contribution of this paper is..."}
```

- `word`：单个英文单词；允许连字符与所有格（直/弯引号）；去空白后 1–50 字符；含空格、数字、中文或其它标点 → `422 INVALID_WORD`；短语不在 MVP。
- `block_id`：必须属于该论文且为文本块；否则 `404 BLOCK_NOT_FOUND`。
- `context_sentence`：可选；缺失时服务端从块原文截取包含该词的一句（≤500 字符）。
- 行为：
  - 按 `(paper_id, normalized_word)` 查/建 `vocabulary_items`；新建时 `source='manual'`、`category='user_focus'`、`rank=NULL`。
  - 已收藏 → `200` 返回原条目（幂等）；新收藏 → `201`。
  - **先提交收藏**，再尽力生成释义（`word-define-v1.0.0`，超时 15s）；生成失败不回滚收藏，`definition_status='pending'`。
  - 命中旧 `source='extracted'` 行时复用该行、不改 `source`；该词已收藏，释义为空时同样为 `pending`（不是 `none`），可通过 10.7.9 重试。
- `201/200`：`VocabularyEntry`（含 `source`、`definition_status`）。
- 错误：`404 PAPER_NOT_FOUND`/`BLOCK_NOT_FOUND`、`409 PAPER_NOT_PARSED`、`422 INVALID_WORD`

#### 10.7.8 ★ `GET /api/v1/vocabulary/lookup`（CR-004）

- 鉴权：JWT；论文归属校验。
- Query：`paper_id`（必填）、`word`（必填，规则同 10.7.7）。
- `200`：

```json
{"item": {"...": "VocabularyItem"} , "entry": {"...": "VocabularyEntry"}}
```

- 未找到条目 → `item=null`；未收藏 → `entry=null`；两者可同时为 null。
- 错误：`404 PAPER_NOT_FOUND`、`422 INVALID_WORD`

#### 10.7.9 ★ `POST /api/v1/vocabulary/{entry_id}/define`（重新生成释义，CR-004）

- 鉴权：JWT；`entry_id` 为个人词库记录 ID（`user_vocabulary.id`），非本人返回 `404 SAVED_WORD_NOT_FOUND`。
- 行为：对条目对应单词重新生成音标/词性/中文释义/语境义/例句译文；已 `ready` 时幂等返回；生成失败仍 `200`，`definition_status='pending'`。
- `200`：`VocabularyEntry`
- 错误：`404 SAVED_WORD_NOT_FOUND`

---

### 10.8 ★ 运行配置 `GET /api/v1/meta`

- 鉴权：无（只返回非敏感配置）。
- `200`：

```json
{
  "api_version": "v1",
  "auth_mode": "jwt",
  "registration_enabled": true,
  "target_languages": ["zh-CN"],
  "upload_limits": {"max_pdf_mb": 50, "max_docx_mb": 20, "max_pdf_pages": 500},
  "polling_interval_seconds": 2
}
```

- 用途：前端决定是否显示登录/注册、上传限制提示、轮询间隔。

### 10.9 ★ 健康检查

- `GET /healthz`：进程存活，`200 {"status":"ok"}`；不校验依赖。
- `GET /readyz`：数据库、Redis、对象存储可用时 `200`，否则 `503`：

```json
{"status": "ok", "checks": {"db": "ok", "redis": "ok", "storage": "ok"}}
```

- 说明：仅暴露给反向代理/编排系统，不进入前端路由。

---

## 11. V1 契约草案：AI 理解（PRD 15.8，MVP 不实现）

> 以下端点不属于 MVP，不注册路由；V1 实现时补充异步/流式策略与限流。共同约束：回答必须引用论文块与页码；论文中没有依据时必须明确说明，不得编造。

### 11.1 `POST /api/v1/ai/explain`

- 请求：

```json
{"paper_id": "p_001", "block_id": "b_121", "selected_text": "The proposed model...", "level": "basic"}
```

- `level`：`basic` / `professional` / `deep`。
- `200`（V1 草案）：

```json
{"explanation": "这句话的意思是……", "citations": [{"block_id": "b_121", "page_number": 4}]}
```

### 11.2 `POST /api/v1/ai/ask`

- 请求：`{"paper_id":"p_001","question":"作者为什么使用 Transformer？"}`
- `200`：

```json
{
  "answer": "……",
  "citations": [{"block_id": "b_121", "page_number": 4, "quote": "..."}],
  "found": true
}
```

- 论文中无答案：`found=false`，`answer` 明确说明“论文未提及”。

### 11.3 `POST /api/v1/ai/summarize`

- 请求：`{"paper_id":"p_001","scope":"section","section_id":"s_003"}`（`scope=paper|section`）
- `200`：

```json
{"summary": "……", "key_points": ["...", "..."]}
```

---

## 12. 与 PRD 15 章的追踪

| PRD | 接口 | 本文实现 | 备注 |
| --- | --- | --- | --- |
| 15.1 | 注册/登录/退出/当前用户 | 10.1.1–10.1.4 | 单用户模式关闭注册 |
| 15.2 | 上传/URL 导入/列表/详情/删除/重命名 | 10.2.1–10.2.6 | 另补原文件流接口；重命名为 CR-001 |
| 15.3 | 解析/任务查询/重试/取消 | 10.3.1–10.3.4 | 异步 + 轮询 |
| 15.4 | 内容/目录/图片/进度 | 10.4.1–10.4.5 | 图片补文件流接口 |
| 15.5 | 翻译/译文/单块翻译/重译/任务进度 | 10.5.1–10.5.5 | 单块任务 `translate_block` |
| 15.6 | 术语 CRUD | 10.6.1–10.6.4 | 系统术语只读 |
| 15.7 | 词库/收藏/删除/复习 | 10.7.1–10.7.9 | 另补论文词汇列表；任意词收藏/查询/释义重试为 CR-004 |
| 15.8 | AI 解释/问答/总结 | 第 11 章（V1 草案） | MVP 不实现 |
| — | 阅读所需补充 | 10.2.7、10.2.8、10.7.6–10.7.9、10.8、10.9 | 均标注 ★ |

---

## 13. 待确认项对接口的影响

> 编号继承 ARCH 第 11 章，共 11 项；本表只列影响接口的项。2026-12-08 负责人已确认按默认假设推进，接口契约按此冻结。

| 编号 | 影响 |
| --- | --- |
| D1 多目标语言 | `target_language` 已存在于请求；MVP 仅 `zh-CN`，其他值返回 `422 VALIDATION_ERROR` |
| D2 单用户/多用户 | `auth_mode` 由 `/meta` 暴露；注册关闭；业务接口不变 |
| D3 批量上传 | **已确认不做（Q3，2026-12-08）**：单文件、单篇导入；不提供批量/并发上传；未来若开启需新增端点，不影响现有契约 |
| D4 Word 导出 | 未来新增导出任务与下载接口；当前无 |
| D5 双语 PDF | 同上 |
| D6 AI 问答进 MVP | 若提前，需要把第 11 章改为异步任务并新增限流/成本控制 |
| D7 词库跨论文共享 | 当前按论文词汇 + 用户收藏；未来可在 `VocabularyEntry` 增加跨论文聚合字段，不破坏现有字段 |
| D8 Zotero | 不涉及 API |
| A1 GPU/内存 | 影响任务耗时与超时阈值，不影响契约 |
| A2 容量目标 | 影响限流默认值与上传上限 |
| A3 全文搜索范围 | MVP 无服务端搜索端点；`q` 仅为简单匹配 |

---

## 14. 变更记录

| 版本 | 日期 | 变更 | 作者 |
| --- | --- | --- | --- |
| v1.0 | 2026-12-08 | 首版：PRD 15 章接口补全、补充阅读接口、鉴权/错误/分页/幂等/异步规范、V1 AI 草案 | 项目架构设计师 |
| v1.1 | 2026-12-08 | CR-001：`PATCH /papers/{id}`、`display_title`/`parsed_title`、`INVALID_TITLE`；CR-004：`POST /vocabulary/collect`、`GET /vocabulary/lookup`、`POST /vocabulary/{entry_id}/define`、`source`/`definition_status`、`INVALID_WORD`，关闭 P3；Q3 单文件口径；CR-002/CR-003 无接口变更 | 项目架构设计师 |
| v1.2 | 2026-12-08 | CR-005：在 Job 对象中明确 `stage` 为任务子状态、`progress` 为处理进度页唯一百分比来源；阶段取值引用实施契约 §5.14；无字段/路径变更 | 项目架构设计师 |
| v1.3 | 2026-12-08 | CR-006：自动词汇提取停用；`display_status` 不再返回 `vocabulary`；`vocabulary_status`/`progress.vocabulary` 保留但未使用；`GET /papers/{id}/vocabulary` 兼容保留、新论文为空；个人词库由 `user_vocabulary` 决定（旧提取词被收藏后可见）；翻译完成即 ready/partial；CR-003 补充矢量图 page crop 为 figure（无新路径） | 项目架构设计师 |

# PaperLingo AI 总体架构设计 v1

| 项目 | 内容 |
| --- | --- |
| 文档编号 | ARCH-PaperLingo-001 |
| 版本 | v1.0 |
| 日期 | 2026-12-08 |
| 作者 | 项目架构设计师（Bot 02） |
| 状态 | 已批准（2026-12-08；负责人批准按默认假设推进） |
| 需求基线 | `docs/PRD/PRD_论文双语阅读与英语学习平台.md`（PRD 1.0，25 章） |
| 项目配置 | `PROJECT_CONTEXT.md` |
| 关联文档 | `DB-数据模型-v1.md`、`API-接口规范-v1.md`、`ADR-001-文档解析器选型-v1.md`、`开发任务书-v1.md` |
| 适用范围 | 第一阶段：项目初始化与架构设计；为第二至第七阶段提供技术基线 |

> 本文件只做设计与决策记录，不包含业务代码。所有写入均未触碰 PRD；PRD 12 章的建议技术栈仅作为输入，最终结论以本文件为准。

---

## 1. 结论摘要

### 1.1 技术栈结论

| 层 | 结论 | 一句话理由 |
| --- | --- | --- |
| 前端 | **确认**：Vue 3 + TypeScript + Vite + Pinia + Element Plus + PDF.js | 与 PRD 建议一致；PDF.js 负责原文页面回退，三者均为成熟且可替换的单体前端方案 |
| 后端 | **确认**：Python 3.12 + FastAPI + Pydantic v2 + SQLAlchemy 2.0 + Alembic | 文档解析（Docling/MinerU）的 Python 生态是决定性因素；FastAPI 适合 REST + 后台任务回调 |
| 数据库 | **确认**：PostgreSQL 16+ | JSONB、部分唯一索引、表达式索引、`NULLS NOT DISTINCT` 直接支撑“活跃任务唯一”“全局/用户术语共存”等约束 |
| 缓存 / 队列 | **确认**：Redis 7+，作为 RQ 的 broker 与幂等键短期缓存 | 解析/翻译必须异步；Redis 是 PRD 已倾向的基础设施 |
| 异步任务框架 | **改判（PRD 未定）**：RQ，通过 `TaskQueue` 端口隔离 | 只依赖 Redis、部署简单、Windows 开发环境可用、内置进度元数据与取消能力；规模上来后可换 Celery，业务代码不改 |
| 文件存储 | **确认**：开发期本地目录，生产期 MinIO / S3 兼容对象存储 | 数据库只存元数据与 `storage_key`，满足“图片二进制不入库” |
| 文档解析 | **条件确认**：MVP 唯一解析器使用 Docling；结论受 ADR-001 的 PoC 与许可证复核约束 | Docling 是三者中唯一同时覆盖 PDF、DOCX、HTML，且具备版面/阅读顺序/图片/表格/公式能力的候选，代码 MIT |
| 翻译 | **确认**：DeepSeek API，仅服务端持有 Key，`TranslationProvider` 端口隔离 | PRD 已定；适配器隔离保证未来可换 OpenAI/Gemini/本地模型 |
| 认证 | **补充**：JWT Bearer + `AUTH_MODE=jwt \| single_user` 双模式 | 兼容 PRD 待确认的“注册登录 vs 单用户”，两种模式共用同一套资源归属校验 |
| 进度反馈 | **补充**：MVP 使用 HTTP 轮询 `GET /jobs/{id}`，不引入 WebSocket | 任务状态可追踪即可；轮询实现简单、可缓存、易排障；后续可平滑加 SSE |

### 1.2 核心设计决策（供后续文档引用）

| 编号 | 决策 | 说明 |
| --- | --- | --- |
| AD-01 | 技术栈基线 | 见 1.1、第 2 章 |
| AD-02 | 端口—适配器架构 | `DocumentParser`、`TranslationProvider`、`LlmClient`、`StorageBackend`、`TaskQueue` 五个端口；业务层不 import Docling / DeepSeek / 云存储 SDK |
| AD-03 | 结构化先行 | 先将 PDF/DOCX/HTML 解析为统一 `PaperDocument` 聚合（章节、块、图片、表格、公式），再翻译；禁止“整篇抽文本直接翻译” |
| AD-04 | 统一 `jobs` 表 | PRD 的 ParseJob / TranslationJob 合并为一张 `jobs` 表，用 `job_type` 区分；生命周期、进度、重试、取消共用一套实现 |
| AD-05 | `document_blocks.order_index` 是阅读流唯一依据 | 全文内唯一；图片块与图注块按该顺序插入阅读流，翻译不得重排 |
| AD-06 | 图片与块的关联单向 | `figure_assets.block_id` 指向图片锚点块，`figure_assets.caption_block_id` 指向图注块；块表不反向引用图片，避免循环外键 |
| AD-07 | 术语保护在服务端完成 | 占位符生成、校验、恢复均在翻译 Worker 内完成；**图片二进制永不进入任何模型请求**，只发送文本块与图注文本 |
| AD-08 | 三层幂等 | 文件 `sha256` 去重、同一论文同一阶段“活跃任务唯一”、可选 `Idempotency-Key` 重放；执行语义为“至少一次执行 + 幂等写入” |
| AD-09 | 任务队列用 RQ | 见 1.1；生产部署以 Linux 为准，Windows 仅开发环境 |
| AD-10 | API 与 Worker 统一同步 ORM | FastAPI 端点用 `def`（线程池执行）+ SQLAlchemy 2.0 同步 Session；Worker 同构。MVP 不需要异步 ORM 的复杂度 |
| AD-11 | 阅读页按章节/游标分段加载 | 长论文不一次性返回全部块；图片懒加载；原始 PDF 用 PDF.js 按页渲染 |
| AD-12 | 认证双模式，资源归属校验不变 | 所有论文、任务、术语、词汇查询都按 `user_id` 过滤；跨用户访问返回 404 而非 403 |

### 1.3 明确不在 MVP 的部分

- 多目标语言（数据库与接口保留 `target_language`，首版只开放 `zh-CN`）。
- 论文 AI 问答、句子解释、章节总结（API 只给 V1 契约草案，不实现）。
- 双语 PDF / Word 导出、批量上传、Zotero 集成、高亮批注、表格单元格翻译。
- 服务端全文检索（MVP 先做前端已加载内容的搜索；服务端检索需 `pg_trgm`/GIN，列入 V1）。
- 多实例水平扩展、读写分离、对象存储 CDN（架构不阻碍，但不在 MVP 验收）。

---

## 2. 技术栈逐项决策

> 判定规则：**确认**＝维持 PRD 建议；**改判**＝与 PRD 建议不同或 PRD 留待后定；**补充**＝PRD 未列但架构必需。退出成本按“现在选定、以后更换”的代价评估，分为低 / 中 / 高。

### 2.1 前端

| 项 | 判定 | 基线 | 理由 | 替代方案 | 退出成本 |
| --- | --- | --- | --- | --- | --- |
| 框架 | 确认 | Vue 3.x + TypeScript 5.x | 组合式 API 适合阅读页这种状态较多但页面不复杂的应用；TS 保障 API DTO 一致性 | React 18/19；Nuxt | **高**：全部页面与组件重写，接口契约与后端不变 |
| 构建 | 确认 | Vite 6.x（初始化时锁定 LTS 邻近版本） | 启动快、配置少；与 Vue 官方脚手架一致 | Webpack、Rsbuild | 中：构建配置与少量环境变量注入需重写 |
| UI 组件库 | 确认 | Element Plus 2.x | 表单、上传、分页、消息等基础组件齐全；阅读页三栏布局需自定义 CSS，不依赖组件库的布局能力 | Naive UI、Ant Design Vue | 中：组件层替换，业务逻辑与页面结构可保留 |
| 状态管理 | 补充 | Pinia 2.x | Vue 官方推荐；按领域拆 store（auth / papers / reader / vocabulary） | 仅 composables 管理状态 | 低：store 可逐步替换为 composables |
| 路由 | 补充 | Vue Router 4.x | SPA 路由与权限守卫 | 无（多页面应用不现实） | 低 |
| PDF 渲染 | 确认 | PDF.js（`pdfjs-dist`） | PRD 已有结论；用于“原文模式”与图片提取失败时的原页回退，不承担文本抽取 | 浏览器内置 PDF 查看器（无法精确跳页/裁剪回退） | 中：回退与定位交互需重写 |
| 单元测试 | 补充 | Vitest | 与 Vite 同构 | Jest | 低 |

### 2.2 后端

| 项 | 判定 | 基线 | 理由 | 替代方案 | 退出成本 |
| --- | --- | --- | --- | --- | --- |
| 语言/运行时 | 确认 | Python 3.12（Docling 要求 ≥3.10；MinerU 要求 ≥3.11,<3.15） | Python 是文档解析与 NLP 生态的默认语言，避免多语言服务拆分 | Node.js + Python 微服务 | 中高：若换主语言，API/服务层重写，解析仍要 Python 子服务 |
| Web 框架 | 确认 | FastAPI 0.11x + Uvicorn | Pydantic v2 校验、自动 OpenAPI、依赖注入简单；同步端点在线程池执行，足够 MVP 并发 | Django + DRF、Flask | 中高：路由、校验、依赖注入重写；接口契约不变 |
| DTO/校验 | 确认 | Pydantic v2 | 请求/响应/解析器 DTO 统一；JSON 输出校验复用 | dataclasses + 手写校验 | 低 |
| ORM | 确认 | SQLAlchemy 2.0（**同步** Session）+ psycopg 3 | API 与 Worker 共用同步代码，降低双引擎/异步 Session 的复杂度；MVP 并发不高，线程池足够 | SQLAlchemy async + asyncpg；Django ORM | 中：模型基本可迁移，Session/事务边界重写 |
| 迁移 | 补充 | Alembic | 与 SQLAlchemy 配套；数据库变更可审计 | 手写 SQL | 低 |
| 任务队列 | **改判** | RQ 2.x（Redis broker） | 见 2.2.1 | Celery、Dramatiq、ARQ | 中：`TaskQueue` 端口隔离，替换不影响业务服务；Worker 入口与重试策略需重写 |
| HTTP 客户端 | 补充 | httpx（同步） | Worker 调 DeepSeek、URL 导入下载共用；超时/重试控制明确 | requests | 低 |

#### 2.2.1 为什么是 RQ 而不是 Celery

- 任务形态：解析是 CPU/内存重任务（每 Worker 并发低），翻译是 I/O 重任务（可并发较高），都不需要 Celery 的复杂编排（chord/chain）与多 broker 支持。
- 部署成本：RQ 只需要 Redis；Celery 的配置面（序列化、结果后端、路由、Beat）更大，MVP 收益低。
- 开发环境：项目开发机为 Windows。Celery 在 Windows 上非官方支持（通常需 solo pool 或 WSL）；RQ 官方支持 Windows，开发体验更稳。生产统一 Linux 容器。
- 可观测性：RQ 的 `job.meta` 可直接承载阶段/进度；任务取消与失败重试接口清晰。
- 退出路径：业务代码只依赖 `TaskQueue` 端口（`enqueue()` / `cancel()` / `fetch_status()`），未来换 Celery 只替换适配器与 Worker 启动方式。

**风险与缓解**：RQ 的定时/延迟任务与任务链能力弱于 Celery。本项目用“每阶段一个任务 + 阶段完成后入队下一阶段”的简单编排，不使用延迟任务链；失败重试在任务内部按块/按阶段处理，不依赖框架级重试。

### 2.3 数据库与基础设施

| 项 | 判定 | 基线 | 理由 | 替代方案 | 退出成本 |
| --- | --- | --- | --- | --- | --- |
| 数据库 | 确认 | PostgreSQL 16+ | 需要 JSONB（作者、术语、bbox、表格结构）、部分唯一索引（活跃任务）、`NULLS NOT DISTINCT`（全局/用户术语共存）、表达式唯一索引（邮箱大小写） | MySQL 8（JSON 与部分索引能力弱）、SQLite（仅本地实验） | **高**：迁移后约束与查询需重写，数据迁移风险高，故在初始化时定死 |
| 缓存/队列 | 确认 | Redis 7+ | RQ broker + 幂等键 TTL 缓存 + 限流计数；不作为业务数据主存储 | RabbitMQ（仅队列）、Memcached（仅缓存） | 中：broker 可换，幂等键可改数据库表 |
| 对象存储 | 确认 | 开发：本地目录（`storage/`）；生产：MinIO 或 S3 兼容 | 原始文件、图片、解析中间产物与数据库解耦；满足“图片二进制不入库” | 直接存数据库（禁止）、NFS | 低：`StorageBackend` 适配器，本地与 S3 两种实现 |
| 反向代理 | 补充 | Nginx | TLS 终止、静态资源、上传大小限制、超时与缓冲区配置 | Caddy、Traefik | 低 |

### 2.4 解析与翻译

| 项 | 判定 | 基线 | 理由 | 替代方案 | 退出成本 |
| --- | --- | --- | --- | --- | --- |
| 文档解析 | 条件确认 | Docling（代码 MIT；模型逐个授权） | 唯一同时覆盖 PDF/DOCX/HTML 的统一结构化方案；版面、阅读顺序、表格、公式、图片分类、OCR 能力齐全；可进程内集成，无需额外服务 | GROBID（仅 PDF、偏元数据/参考文献）、MinerU（条件许可证、部署更重） | 中：`DocumentParser` 端口隔离；换解析器只重写适配器并重跑质量测试集 |
| 元数据/参考文献增强 | 暂不采用 | GROBID（Apache-2.0） | 若 Docling 的标题/作者/参考文献质量不达标，再以独立服务方式补充；MVP 不引入第二个解析栈 | — | 低：独立 HTTP 服务，不侵入业务 |
| 复杂/扫描 PDF 回退 | 暂不采用 | MinerU（许可证待审） | ADR-001 结论：先不集成；仅当 PoC 证明 Docling 对扫描件/复杂公式不达标，且许可证审核通过后启用 | — | 中：新增解析适配器与部署资源 |
| 翻译 | 确认 | DeepSeek API（服务端 Key） | PRD 已定；JSON Output 便于结构化校验；成本可控的分块策略 | OpenAI、Gemini、本地模型 | 低：`TranslationProvider` 适配器 |
| 词汇提取 | 补充 | 规则过滤 + LLM 评分/释义（通过通用 `LlmClient`） | 先用词频/停用词/专名过滤压候选，再让模型评分并给上下文释义，控制 Token | 纯词典、纯模型 | 低：提取策略可迭代，不影响存储模型 |

### 2.5 认证与接口风格

| 项 | 判定 | 基线 | 理由 | 替代方案 | 退出成本 |
| --- | --- | --- | --- | --- | --- |
| 认证 | 补充 | JWT（HS256）+ Argon2id 密码哈希 + `token_version` 失效机制；`AUTH_MODE` 支持 `jwt` / `single_user` | 多用户模式满足注册登录；单用户模式自动落到种子用户，接口形态不变，兼容待确认项 D2 | 服务端 Session + Cookie、OAuth | 低中：认证中间件替换，资源归属逻辑不变 |
| API 风格 | 补充 | REST `/api/v1`，JSON；任务异步入口返回 202 + `job_id` | PRD 接口清单本身是 REST 语义 | GraphQL、gRPC | 高：前端调用层全部重写 |
| 实时性 | 补充 | 轮询任务状态（默认 1–2 秒） | MVP 无需推送；轮询可用缓存与退避，排障容易 | SSE、WebSocket | 低：新增端点即可，不影响现有契约 |

---

## 3. 系统上下文

```mermaid
flowchart LR
    U[用户浏览器 Vue SPA] -->|HTTPS| N[Nginx 反向代理]
    N -->|静态资源| FE[前端构建产物]
    N -->|/api/v1| API[FastAPI API 进程]
    API --> PG[(PostgreSQL)]
    API --> RD[(Redis)]
    API --> ST[(对象存储 / 本地 storage)]
    API -->|入队| Q[[RQ 队列]]
    Q --> WP[解析 Worker]
    Q --> WT[翻译 Worker]
    Q --> WV[词汇 Worker]
    Q --> WM[维护 Worker]
    WP --> PG
    WP --> ST
    WP --> DOC[Docling 解析库]
    WT --> PG
    WT -->|仅文本：块文本 + 上下文 + 术语表| DS[DeepSeek API]
    WV --> PG
    WV -->|候选词与上下文| DS
    WM --> PG
    WM --> ST
```

边界说明：

- **API 进程不执行解析与翻译**，只做校验、CRUD、任务编排与查询，保证长任务不占用 HTTP 请求。
- **翻译 Worker 是唯一允许访问 DeepSeek 的业务进程**；解析 Worker 代码层面不引入翻译客户端。
- **对象存储是原始文件的唯一真实来源**；解析结果、图片、译文均落库或落对象存储，但图片/文件二进制绝不进数据库。
- URL 导入需要外网访问，由独立的下载步骤执行，强制经过 SSRF 防护（见 9.2）。

---

## 4. 模块划分与依赖方向

### 4.1 后端模块

| 模块 | 职责 | 允许依赖 | 禁止依赖 | 对应 PRD |
| --- | --- | --- | --- | --- |
| `app/api/v1` | 路由、参数绑定、鉴权依赖、响应序列化 | `schemas`、`services`、`core` | 直接 import `db.models` 做复杂查询；import 任何适配器 | 15 章 |
| `app/schemas` | 请求/响应/端口 DTO（Pydantic） | `core` | `services`、`db.models`、适配器 | 12、14、15 章 |
| `app/services` | 业务编排：上传、论文、任务、阅读、翻译、术语、词汇、进度 | `db.models`、`ports`、`schemas`、`core` | **不得 import `docling`、`openai`/DeepSeek SDK、boto3 等第三方具体实现** | 6–11、13、17 章 |
| `app/db/models` | SQLAlchemy 模型、枚举常量、约束 | `core` | `services`、`api`、适配器 | 14 章 |
| `app/ports` | Protocol 定义与端口 DTO：`DocumentParser`、`TranslationProvider`、`LlmClient`、`StorageBackend`、`TaskQueue` | `schemas`、`core` | 任何具体适配器 | 12.5、12.6、12.7 |
| `app/adapters/parsers/docling` | Docling 适配器：原始文件 → 统一 `ParsedDocument` | `ports`、`schemas`、docling | `services`、`api` | 6、12.5 |
| `app/adapters/translators/deepseek` | DeepSeek 适配器：翻译与通用 LLM 调用 | `ports`、`schemas`、httpx | `services`、`api`（可被 task 组合根注入） | 8、12.6 |
| `app/adapters/storage` | 本地 / S3 存储实现，返回 `storage_key` | `ports`、core | `services`、`api` | 12.4 |
| `app/adapters/queue` | RQ 实现：入队、状态查询、取消 | `ports`、rq、redis | `services`、`api` | 12.7 |
| `app/tasks` | RQ 任务入口：解析、翻译、词汇、URL 导入、清理；只调用 `services` | `services`、组合根、`core` | 直接写 SQL 或直接调用 Docling | 12.7、13 章 |
| `app/vocabulary` | 候选词过滤、评分、释义组装（使用 `LlmClient` 端口） | `ports`、`schemas`、`core` | `api`、具体 SDK | 9 章 |
| `app/core` | 配置、日志、错误类型、鉴权、URL 防护、请求上下文 | 无（仅标准库/框架） | 业务模块 | 16、17 章 |
| `app/container` | 组合根：按配置装配适配器与队列 | 全部适配器与 services | — | — |

依赖方向总则：

```text
api → services → ports ← adapters
        │                     ↑
        ├→ db/models          │
        └→ schemas            │
tasks → services ─────────────┘（经 container 注入适配器）
core ← 所有模块（只依赖 core 的配置/错误/日志）
```

强制规则：

1. `services` 只依赖端口，不感知具体实现；换解析器、翻译服务、存储或队列时，业务层零改动。
2. `adapters` 之间互不依赖；解析器不调用翻译器。
3. `tasks` 是唯一把“作业负载”翻译成服务调用的地方；HTTP 层不直接入队。
4. 解析器输出不污染领域模型：Docling 的 `DoclingDocument` 只存在于适配器内部，出口必须是统一 DTO。

### 4.2 前端模块

| 模块 | 职责 | 依赖方向 |
| --- | --- | --- |
| `views/` | 页面：Dashboard、Upload、Reader、Vocabulary、Review、Settings、Login | 可依赖 components / stores / api |
| `components/` | 展示与交互：双语块、图片查看器、PDF 预览、词汇卡片、任务进度、目录树 | 只依赖 props / 少量组合式函数；**不直接调用 fetch** |
| `stores/` | Pinia 领域状态：auth、papers、reader、vocabulary、jobs | 依赖 `api/` 客户端与 types |
| `api/` | 按领域拆分的 HTTP 客户端与 DTO 类型 | 依赖全局 fetch 封装；不依赖视图 |
| `router/` | 路由与登录守卫 | 依赖 stores/auth |
| `types/` | 由 API 契约生成/维护的 TypeScript 类型 | 无 |

规则：组件不保存跨页面业务状态；阅读进度、阅读模式、词汇收藏等状态集中在 store；任何 DeepSeek Key 都不允许出现在前端环境变量或打包产物中。

### 4.3 建议目录结构

```text
Project1/
├── docs/
│   ├── PRD/
│   ├── architecture/          # 本文件、ADR、开发任务书
│   ├── database/
│   ├── api/
│   └── testing/
├── frontend/
│   ├── src/
│   │   ├── api/
│   │   ├── components/
│   │   ├── composables/
│   │   ├── router/
│   │   ├── stores/
│   │   ├── styles/
│   │   ├── types/
│   │   └── views/
│   ├── public/
│   ├── tests/
│   └── package.json
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── container.py
│   │   ├── api/v1/
│   │   ├── core/
│   │   ├── db/
│   │   │   ├── models/
│   │   │   └── migrations/
│   │   ├── ports/
│   │   ├── adapters/
│   │   │   ├── parsers/
│   │   │   ├── translators/
│   │   │   ├── storage/
│   │   │   └── queue/
│   │   ├── schemas/
│   │   ├── services/
│   │   ├── tasks/
│   │   └── vocabulary/
│   ├── tests/
│   ├── pyproject.toml
│   └── alembic.ini
├── storage/                    # 运行期数据，不入库、不提交
│   ├── original/
│   ├── figures/
│   ├── parsed/
│   └── tmp/
├── scripts/
├── .env.example
├── .gitignore
└── README.md
```

> 目录在对应阶段开工前不创建业务代码；`storage/` 由运行期生成，`.env` 永不提交。

---

## 5. 核心流程时序：上传 → 解析 → 术语 → 翻译 → 词汇

### 5.1 时序图

```mermaid
sequenceDiagram
    autonumber
    participant U as 用户
    participant FE as 前端
    participant API as FastAPI
    participant ST as 对象存储
    participant DB as PostgreSQL
    participant Q as RQ 队列
    participant WP as 解析 Worker
    participant DOC as Docling
    participant WT as 翻译 Worker
    participant TS as 术语服务
    participant DS as DeepSeek
    participant WV as 词汇 Worker

    U->>FE: 选择 PDF / DOCX 或输入 URL
    FE->>API: POST /papers/upload 或 /papers/import-url
    API->>API: 校验大小/魔术字节/URL 安全
    API->>DB: 文件 sha256 去重查询
    alt 重复文件
        API-->>FE: 409 PAPER_DUPLICATE（含已有 paper_id）
    else 新文件
        API->>ST: 写入原始文件（storage_key 由服务端生成）
        API->>DB: 创建 papers（parse_status=queued）
        API->>DB: 创建 jobs(type=parse, status=queued)
        API->>Q: 入队解析任务
        API-->>FE: 201/202 {paper_id, job_id}
    end

    Q->>WP: 执行解析任务
    WP->>DB: 置 job=running, stage=layout
    WP->>ST: 读取原始文件
    WP->>DOC: 解析为统一文档结构（含 bbox）
    DOC-->>WP: 章节 / 块 / 图片 / 表格 / 公式
    WP->>ST: 保存图片资源（原图不修改，记录 sha256）
    WP->>DB: 事务写入 sections / blocks / figures；paper=parsed
    WP->>DB: job=succeeded；创建 jobs(type=translate)
    WP->>Q: 入队翻译任务

    Q->>WT: 执行翻译任务
    WT->>DB: 置 job=running, stage=prepare
    WT->>DB: 读取可翻译块（排除公式/代码/参考文献）
    WT->>TS: 加载系统+用户术语，生成保护 Span 与占位符
    TS-->>WT: 占位符映射表 + 术语表版本
    loop 按 Token 预算分块
        WT->>DS: 块文本 + 章节上下文 + 术语 + 目标语言（JSON 输出）
        DS-->>WT: 结构化译文
        WT->>WT: JSON 校验 / 占位符完整性校验 / 恢复术语
        alt 校验失败
            WT->>DS: 有限指数退避重试（上限内）
        else 成功
            WT->>DB: upsert TranslationSegment（is_current），更新 block 状态
        end
        WT->>DB: 更新 job 进度（completed/total）
    end
    WT->>DB: 汇总：全部成功或部分失败（partial）；job 结束
    WT->>Q: 入队词汇提取任务

    Q->>WV: 执行词汇任务
    WV->>DB: 读取正文块（仅英文原文）
    WV->>WV: 停用词/专名/模型名/机构名过滤
    WV->>DS: 候选词 + 上下文 → 评分/释义（分批）
    WV->>DB: 写入 vocabulary_items（10–30 个/篇）
    WV->>DB: paper 词汇状态置 succeeded；job 结束

    FE->>API: GET /papers/{id}/content?section_id=...
    API->>DB: 按 order_index 查询块与图片/译文
    API-->>FE: 结构化块流（原文+译文+图片+模式状态）
    FE->>API: GET /jobs/{id}（轮询 1–2 秒）
    API-->>FE: 阶段、进度、计数、错误
```

### 5.2 阶段编排规则

1. 上传/导入成功后**默认自动**启动解析；解析成功后自动启动翻译；翻译结束后自动启动词汇提取。用户也可通过显式接口重新触发失败阶段。
2. 每阶段独立一个 `jobs` 行；`job_type` 分别为 `parse` / `translate` / `vocabulary`。不把三阶段塞进一个超长任务，保证失败可定位、可单独重试、可取消。
3. **术语保护不是独立队列任务**：它是 `translate` 任务的 `prepare` 阶段（纯本地匹配与占位符生成，无外部依赖，耗时可忽略）。这样避免任务碎片化，同时满足 PRD“先术语、后翻译”的顺序。
4. 阶段前置条件由服务层强校验：`parse` 成功前不允许 `translate`；`translate` 前必须有结构化块；`vocabulary` 需要解析成功（翻译不是硬前置，词汇可基于原文提取；MVP 默认在翻译后执行，以便同时利用译文语境）。
5. 进度聚合：前端以各阶段权重展示总体进度（建议：上传 5%、解析 35%、翻译 50%、词汇 10%，可配置）；单个 `jobs` 的 `progress` 始终是 0–100。

### 5.3 状态机

**papers 分阶段状态**（`parse_status` / `translation_status` / `vocabulary_status` 三者同构）：

```text
not_started → queued → running → succeeded
                            ├→ partial（翻译部分块失败时）
                            └→ failed
running → （取消）→ not_started（无产出）或 partial（有部分产出）
failed/partial → queued（重试，生成新 job）
```

**document_blocks.translation_status**：

```text
pending → translating → succeeded
                      ├→ failed（可重试）
                      └→ stale（术语表/Prompt 变更后需重译）
formula / code / reference 等不可译块：skipped
```

**jobs.status**：

```text
queued → running → succeeded
   │         ├→ failed
   │         └→ cancel_requested → canceled
   └→ canceled（尚未执行）
```

**显示状态推导**（API 返回 `display_status`）：

| 条件 | display_status |
| --- | --- |
| URL 导入中或原始文件未落盘 | `importing` |
| `parse_status ∈ {queued, running}` | `parsing` |
| `translation_status ∈ {queued, running}` | `translating` |
| `vocabulary_status ∈ {queued, running}` | `vocabulary` |
| 解析成功，且翻译 `succeeded`，词汇非 running | `ready` |
| 任一阶段 `partial`，或存在失败块但主体可用 | `partial` |
| `parse_status=failed`，或翻译全部失败且无可用译文 | `failed` |

---

## 6. 图片位置恢复的数据结构（具体到字段）

> 目标：满足 PRD 6.3 与 19.2——图片像素不变、原图保存在对应阅读位置、图注可翻译、提取失败不静默删除、可回退原始 PDF 页面。以下字段与 `DB-数据模型-v1.md` 保持一致。

### 6.1 阅读流的基本不变量

1. `document_blocks.order_index` 在**一篇论文内全局唯一**，从 0（或 1）连续递增，定义唯一阅读顺序；章节、块、图片、图注、表格、公式全部进入同一条流。
2. 图片必须有**锚点块**（`block_type='figure'`）；图注是紧随其后的独立块（`block_type='caption'`），两者通过 `figure_assets` 关联。
3. 翻译只修改文本块/图注块的内容，**不得修改 `order_index`**；图片二进制从不参与翻译请求。
4. 图片块与图注块在流中的相对顺序由解析器给出，翻译后保持不变。
5. 所有图片必须可追溯到原始页面（`page_number` + `source_bbox`），用于提取失败时回退到 PDF.js 原页。

### 6.2 块表中的图片相关字段（`document_blocks`）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | UUID | 块主键；原文与译文的对应锚点 |
| `paper_id` | UUID | 所属论文 |
| `section_id` | UUID NULL | 所属章节；页眉页脚等可为空 |
| `page_number` | INT NULL | 1 起始的 PDF 页码；DOCX 可能为空 |
| `order_index` | INT NOT NULL | 全文唯一阅读序号（核心字段） |
| `block_type` | TEXT | `figure` / `caption` / `table` / `formula` / `code` / `heading` / `paragraph` / `citation` / `reference` / `list` / `footnote` |
| `raw_text` | TEXT NULL | 原文（图片块通常为空；表格块可为提取的 HTML/JSON 文本） |
| `normalized_text` | TEXT NULL | 用于翻译的规范化文本；图片块为空 |
| `translation_status` | TEXT | 图片块固定 `skipped`；图注块走正常翻译流程 |
| `protected_terms` | JSONB | 术语占位符映射（见 7.3） |
| `table_data` | JSONB NULL | 表格块的行列/合并单元格结构；MVP 不翻译单元格 |
| `bbox_x1` / `bbox_y1` / `bbox_x2` / `bbox_y2` | NUMERIC(9,3) NULL | 页面坐标；PDF 使用 pt，原点左下；DOCX 为空 |
| `bbox_unit` | TEXT | 默认 `pt` |
| `bbox_origin` | TEXT | 默认 `bottom-left`（PDF 原生坐标系） |
| `created_at` / `updated_at` | TIMESTAMPTZ | 审计 |

### 6.3 图片资源表字段（`figure_assets`）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `id` | UUID | 图片资源主键 |
| `paper_id` | UUID | 所属论文 |
| `block_id` | UUID NOT NULL | **图片锚点块**；与 `document_blocks.id` 一对多？否——一张图对应一个锚点块，数据库加唯一约束 |
| `caption_block_id` | UUID NULL | 图注块；一张图最多一个图注块 |
| `storage_key` | TEXT NULL | 对象存储键（如 `figures/{user_id}/{paper_id}/{figure_id}.png`），**不是用户可控路径**；`unavailable` 时为空 |
| `mime_type` | TEXT | `image/png`、`image/jpeg` 等 |
| `width_px` / `height_px` | INT NULL | 像素尺寸；用于前端保留宽高比 |
| `file_size_bytes` | BIGINT NULL | 文件大小 |
| `sha256` | CHAR(64) NOT NULL | 原图哈希；验收时用像素/哈希校验“图片未被修改” |
| `page_number` | INT NULL | 原始页码 |
| `order_index` | INT NOT NULL | 图片在全文中的顺序（与锚点块的 `order_index` 一致或同序） |
| `fig_label` | TEXT NULL | 如 `Figure 1`、`Table 2` |
| `extraction_source` | TEXT | `embedded_image` / `vector_region` / `page_screenshot` |
| `extraction_status` | TEXT | `extracted` / `fallback_page_crop` / `unavailable` |
| `bbox_x1` / `bbox_y1` / `bbox_x2` / `bbox_y2` | NUMERIC(9,3) NULL | 图片区域在页面中的坐标；用于矢量图裁剪 |
| `page_width_pt` / `page_height_pt` | NUMERIC(9,3) NULL | 原页面尺寸；用于坐标换算与裁剪 |
| `dpi` | INT NULL | 页面截图/裁剪时的渲染 DPI |
| `alt_text` | TEXT NULL | 图注纯文本副本，便于无障碍与搜索 |
| `created_at` | TIMESTAMPTZ | 审计 |

**约束规则**：

- 唯一约束：`figure_assets(block_id)` 唯一；`figure_assets(caption_block_id)` 在非空时唯一。
- 一致性检查：`extraction_status='unavailable'` 时 `storage_key` 必须为空；其它状态必须非空。
- **禁止在数据库任何表新增 `BYTEA`/大对象字段存储用户文件内容**；图片、原始 PDF、解析中间产物一律写入 `StorageBackend`，数据库只存键与元数据。

### 6.4 阅读流恢复算法（服务端输出 + 前端渲染规则）

服务端 `GET /papers/{id}/content` 按 `order_index` 返回块流，并对 `block_type ∈ {figure, table}` 附加关联对象：

```json
{
  "block_id": "b_018",
  "order_index": 37,
  "section_id": "s_003",
  "page_number": 4,
  "block_type": "figure",
  "original_text": null,
  "translated_text": null,
  "translation_status": "skipped",
  "bbox": {"x1": 118.2, "y1": 402.5, "x2": 481.9, "y2": 610.1, "unit": "pt", "origin": "bottom-left"},
  "figure": {
    "figure_id": "f_007",
    "url": "/api/v1/figures/f_007/file?st=<signed>",
    "mime_type": "image/png",
    "width": 1420,
    "height": 830,
    "fig_label": "Figure 1",
    "extraction_status": "extracted",
    "caption_block_id": "b_019",
    "caption_original": "Figure 1. Architecture of the proposed framework.",
    "caption_translated": "图 1. 所提出框架的整体架构。",
    "fallback": {"page_number": 4, "pdf_url": "/api/v1/papers/p_001/file?st=<signed>"}
  }
}
```

前端渲染规则：

1. 按 `order_index` 顺序渲染块；遇到图片块，渲染图片（`figure.url`）+ 图注原文/译文（来自 `caption_block_id` 对应块，或接口聚合成 `caption_original/translated`）。
2. 图注块本身仍在块流中返回，前端需按 `caption_block_id` 去重，避免图注渲染两次。
3. `extraction_status='fallback_page_crop'`：显示裁剪图；若裁剪也失败，按 `unavailable` 处理。
4. `extraction_status='unavailable'`：显示“图片提取失败”占位卡片，提供“查看原始页面”按钮，跳转 PDF.js 到 `page_number`；**不得删除该图片块或静默跳过**。
5. 图片宽高比由 `width_px/height_px` 决定；CSS 只允许 `max-width:100%`，禁止强制拉伸。
6. 图片懒加载：块进入视口附近才请求 `/figures/{id}/file`；原始 PDF 仅按需加载当前页附近页面。

### 6.5 失败与回退矩阵（对应 PRD 6.3、18、19.2）

| 解析结果 | `extraction_status` | 存储内容 | 页面表现 |
| --- | --- | --- | --- |
| 成功提取嵌入图/矢量区域 | `extracted` | 原图文件 + bbox + sha256 | 原图按原位置显示 |
| 只能按页面区域裁剪 | `fallback_page_crop` | 页面渲染裁剪图 + dpi + bbox | 显示裁剪图；标注“页面截图” |
| 无法提取也无法裁剪 | `unavailable` | 无图片文件；保留页码/bbox | 占位提示 + 原页入口 |
| 解析器整体失败 | 无 figure 记录 | 原始文件仍在存储 | 论文标记失败，原文可下载；可重试 |

### 6.6 行内公式的表示约定（补充）

- 独立公式块：`block_type='formula'`，原文原样保存，`translation_status='skipped'`，永不送翻译。
- 行内公式：解析器/适配器若能识别，在 `normalized_text` 中以 `$...$` 包裹后原样透传；翻译提示词要求原样保留 `$...$` 内容，校验器比对翻译前后的公式片段数量与内容，不一致则重试或标记失败。
- 无法识别的行内公式按普通文本处理，属于已知风险；解析测试集必须包含行内公式段落，若损坏率高再评估公式识别增强（不阻塞 MVP）。

---

## 7. 错误边界与幂等设计

### 7.1 阶段错误边界

| 边界 | 保证 | 失败处理 | 重试单元 |
| --- | --- | --- | --- |
| 上传 / URL 导入 | 原始文件要么完整落盘且数据库有记录，要么两者都不存在；临时文件用后删除 | 大小/格式/SSRF 校验失败立即拒绝；下载失败删除临时文件 | 整个导入 |
| 解析 | **原始文件只读，任何情况下不被覆盖/删除**；结构化结果按 `document_version` 整体提交 | 解析失败：`parse_status=failed`，已完成图片/块不发布（整版回滚）；原始文件可下载 | 整篇解析 |
| 术语准备 | 不写正式译文；占位符映射完整后才进入翻译 | 术语加载失败：翻译任务失败，不产生半成品译文 | 翻译任务 |
| 翻译 | 每个块独立事务；失败块保留原文；已完成块不受影响；“后续重试不破坏已完成翻译” | 单块失败标 `failed`；任务可 `partial`；占位符缺失/JSON 非法走有限重试，超限后标记失败 | 单块 / 单批 |
| 词汇提取 | 失败不影响阅读与已有译文 | `vocabulary_status=failed`；可单独重试 | 整篇词汇 |
| 删除论文 | 先隐藏（软删），文件清理异步进行；清理失败不复活论文 | 清理任务重试；墓碑保留直到清完 | 清理任务 |
| Worker 崩溃 | 已提交事务不回滚；未完成块保持 `translating`/`pending` | `heartbeat_at` 超时的 running 任务由维护任务标记 `failed`，可重试 | 任务 |

### 7.2 幂等设计

**第一层：文件级**

- 上传时计算 `sha256`；同一用户、未删除论文中，相同 `sha256` 只允许一条。
- 命中重复：返回 `409 PAPER_DUPLICATE`（附已有 `paper_id`），由用户选择打开或重命名后另存（MVP 不自动复制）。

**第二层：任务级**

- 数据库部分唯一索引保证同一论文同一阶段最多一个活跃任务（`queued`/`running`）。
- 重复提交 `POST /papers/{id}/parse`、`POST /papers/{id}/translate`：若已有活跃任务，返回该任务（`200`，`deduplicated=true`），不新建。
- `translate_block` 按 `(paper_id, job_type, block_id)` 保证单块唯一；整篇翻译运行时禁止并发单块重译（服务层返回 `409 JOB_ACTIVE`）。
- 阶段前置状态检查：未解析成功时翻译请求直接被拒绝，避免“空任务”。

**第三层：请求级**

- `POST` 可带 `Idempotency-Key`；服务端以 `user_id + key` 在 Redis 存 `request_hash → response`（TTL 24h）。
- 同 key 同请求体：重放缓存的响应，加响应头 `Idempotent-Replay: true`。
- 同 key 不同请求体：`409 IDEMPOTENCY_KEY_REUSED`。
- Redis 不可用时，依赖第一、二层自然幂等；上传去重不依赖 Redis。

**执行语义**

- RQ 是“至少一次”执行模型，因此所有写操作必须幂等：块状态更新、译文 upsert（按 `block_id + config_fingerprint` 判重）、进度更新、词汇写入（`paper_id + normalized_word` 唯一）、图片写入（`block_id` 唯一 + 文件哈希）。
- 失败重试创建新的 `jobs` 行（`retry_of_id` 指向旧任务），旧任务保留审计；重试从阶段起点执行，已成功的块/译文通过查询跳过，不重复调用 DeepSeek。

**取消语义**

- 取消请求只置 `cancel_requested_at`；Worker 在“块之间、页面之间、阶段之间”检查标记，协作式退出。
- 已完成的译文保留（满足 PRD“已成功翻译段落可复用”）；取消后的任务状态为 `canceled`，论文阶段状态按是否有产出置 `not_started` 或 `partial`。
- 解析器内部的单页模型推理无法强杀；取消延迟以单个解析批次为上限，需在 API 文档中如实说明。

---

## 8. 安全设计摘要

> 完整接口级安全约定见 `API-接口规范-v1.md`；数据库权限见 `DB-数据模型-v1.md`。

| 威胁 | 控制措施 |
| --- | --- |
| SSRF（URL 导入） | 仅允许 `http/https`；解析 DNS 后拒绝回环、私网、链路本地、组播、云元数据地址；重定向逐跳复检且最多 3 次；连接 5s / 读取 30s 超时；下载上限 50MB；内容类型白名单；不允许访问 `.local`、`.internal` |
| 恶意文件/压缩炸弹 | 扩展名 + MIME + 魔术字节三重校验；PDF 页数上限（默认 500）；DOCX 解压后大小与条目数上限；拒绝加密/损坏文件；Worker 容器资源限制 |
| 路径穿越 | 存储键完全由服务端生成，不使用用户文件名作为路径；下载接口按数据库键读取 |
| 越权访问 | 所有资源查询带 `user_id` 归属过滤；跨用户一律 404；JWT `token_version` 失效；单用户模式也保留归属字段 |
| 媒体资源访问 | 图片与原始文件支持 Bearer 或短期签名 URL（绑定资源/用户/过期，默认 15 分钟）；不提供公开直链；签名参数不写日志；过期后重新获取内容/详情刷新 |
| API Key 泄漏 | DeepSeek Key 只在服务端环境变量/密钥管理中；不写日志、不进 Git、不返回前端；错误信息不回显 Key |
| 提示词注入 | 论文文本视为不可信数据，永不拼接进系统指令；固定系统提示词 + JSON Schema 校验；模型输出不执行任何指令、不触发工具 |
| 图片/内容外泄 | 图片二进制从不发送给 DeepSeek；只发送文本块与图注文本；UI 明示哪些内容会发送 |
| 日志泄露 | 结构化日志只记录 ID、状态、耗时；不记录全文、译文、Key；请求体日志脱敏 |
| 许可证风险 | 依赖与模型权重建立第三方许可证清单；集成前审核；AGPL 项目仅可参考思路，不复制代码 |

补充约定：

- 认证：密码 Argon2id；JWT 有效期 24h；登出通过递增 `users.token_version` 使旧令牌失效（MVP 为“全员登出”语义，接口文档明确）。
- CORS：仅允许配置的前端 Origin；Bearer Token 不使用 Cookie，CSRF 风险低。
- 限流：登录、上传、翻译、AI 接口按用户/IP 限流；具体值见 API 文档。
- 生产 TLS 终止于 Nginx；Worker 不暴露公网端口。

---

## 9. 部署架构

### 9.1 MVP 部署形态（单机 Compose，可平滑拆分）

```mermaid
flowchart TB
    subgraph Internet
        B[用户浏览器]
    end
    subgraph Host[Single Linux Host / Docker Compose]
        NG[Nginx :443]
        FE[frontend 静态文件]
        API[api 容器 FastAPI]
        W1[worker-parse]
        W2[worker-translate]
        W3[worker-vocab]
        WM[worker-maint]
        PG[(postgres 16)]
        RD[(redis 7)]
        MIN[(minio / 本地卷)]
        VOL[(卷: pgdata / minio / docling 模型缓存)]
    end
    DS[DeepSeek API]
    B --> NG
    NG --> FE
    NG -->|/api/v1| API
    API --> PG
    API --> RD
    API --> MIN
    W1 --> PG
    W1 --> MIN
    W1 --> VOL
    W2 --> PG
    W2 --> RD
    W2 --> DS
    W3 --> PG
    W3 --> RD
    W3 --> DS
    WM --> PG
    WM --> MIN
```

| 服务 | 镜像/进程 | 并发建议 | 说明 |
| --- | --- | --- | --- |
| `frontend` | Nginx + 静态产物 | — | `/api` 反代到后端 |
| `api` | Uvicorn（多 worker） | 2–4 uvicorn worker | 只做 CRUD/查询，性能瓶颈在 DB |
| `worker-parse` | `rq worker parse` | 并发 1（高内存） | Docling 模型常驻；容器内存 ≥4GB 起步，按 PoC 调整 |
| `worker-translate` | `rq worker translate` | 并发 4（I/O 型） | 只此容器配置 DeepSeek Key |
| `worker-vocab` | `rq worker learning` | 并发 2 | 复用 DeepSeek 客户端 |
| `worker-maint` | `rq worker maintenance` | 并发 1 | 清理、心跳超时回收 |
| `postgres` | PostgreSQL 16 | — | 数据卷持久化；定期备份 |
| `redis` | Redis 7 | — | 开启 AOF；仅内网 |
| `minio` | MinIO | — | 生产对象存储；开发可换本地目录 |

### 9.2 环境与配置

- 开发：Windows 11；Python venv、Node；PostgreSQL/Redis 可用 Docker Desktop 或本机服务；Docling 在 Windows 本地可运行。
- 生产：Linux 主机 + Docker Compose；解析 Worker 镜像内置 Docling 及模型缓存卷，启动不依赖公网下载。
- 配置全部来自环境变量（`.env.example` 提供键名与默认值，不含真实密钥）；`DEEPSEEK_API_KEY` 只注入翻译/词汇 Worker 与需要 AI 的 API 实例。
- 备份：PostgreSQL 每日逻辑备份 + 对象存储同步；原始论文与导出文件保留策略由负责人确认。
- 健康检查：`/healthz`（存活）与 `/readyz`（DB/Redis/存储可用）；Worker 由 RQ 心跳与维护任务监控。

### 9.3 容量假设（非承诺，待 A1/A2 确认）

- 单部署：≤10 个并发活跃用户；≤50MB/≤500 页的 PDF；DOCX ≤20MB。
- 同一论文同一阶段同时只跑一个任务；解析串行、翻译可并发多篇。
- 轮询频率 1–2 秒；长论文按章节分页加载，单次内容响应建议 ≤200 块。

---

## 10. 与 PRD 的追踪（架构层）

| PRD 编号 | 需求 | 架构落点 |
| --- | --- | --- |
| PRD-001 | PDF 上传 | 上传接口 + 文件校验 + 原始文件存储 + 解析任务 |
| PRD-002 | DOCX 上传 | 同一上传链路；Docling DOCX 适配器 |
| PRD-003 | URL 导入 | 独立下载步骤 + SSRF 防护 + HTML/PDF 解析 |
| PRD-004 | 文档结构解析 | `PaperDocument` 聚合、`DocumentParser` 端口、`order_index` 阅读流 |
| PRD-005 | 图片保留 | `figure_assets` + 锚点块/图注块 + 原图哈希 + 回退矩阵 |
| PRD-006 | 公式保护 | `block_type='formula'` + 不送翻译 + 原样渲染 |
| PRD-007 | 术语保护 | 占位符机制 + 术语表版本 + 完整性校验（第 7 章） |
| PRD-008 | DeepSeek 翻译 | `TranslationProvider` + 分块 + JSON 校验 + 重试 + 缓存指纹 |
| PRD-009 | 双语阅读 | 块级原文/译文对应 + 三种阅读模式 + 分段加载 |
| PRD-010 | 词汇提取 | 规则过滤 + LLM 评分 + `vocabulary_items`（10–30 个/篇） |
| PRD-011 | 个人词库 | 用户收藏表 + 复习表 + 词库接口 |
| PRD-012 | 阅读进度 | `reading_progress`（用户+论文唯一） |
| PRD-013 | 任务管理 | 统一 `jobs` 表 + 状态机 + 取消/重试 + 心跳回收 |
| PRD-014 | 安全和权限 | 第 8 章 + API 鉴权/SSRF/限流 + 资源归属 |
| PRD-015 | 论文 AI 问答 | V1 契约草案，MVP 不实现 |

---

## 11. 待负责人确认事项（统一登记）

> **2026-12-08 负责人决策**：批准五份架构文档，D1–D8、A1–A3 按本节默认假设推进。默认值自此作为实施基线，但**不代表最终产品范围**；后续范围变更仍须回写 PRD、升版本并更新本文件。以下 11 项保留原问题描述，便于追溯。

### 11.1 产品范围（PRD 22.2 / 项目配置第八节，8 项）

| 编号 | 问题 | 架构默认假设 | 影响 |
| --- | --- | --- | --- |
| D1 | 首版只做英译简中，还是预留多目标语言？ | 首版仅 `zh-CN`；数据库与接口保留 `target_language` | 翻译缓存键、术语、Prompt |
| D2 | 首版是否需要注册登录，还是先做单用户？ | 双模式：默认 `jwt`；可切 `single_user` | 认证模块、前端登录页、部署 |
| D3 | 是否允许批量上传？ | MVP 单文件；接口按可扩展设计 | 上传接口、进度展示 |
| D4 | 是否需要导出翻译后的 Word？ | MVP 不做；预留 `export` 任务类型 | 存储、异步任务 |
| D5 | 是否需要生成双语 PDF？ | MVP 不做；以结构化 HTML 阅读器为准 | 前端渲染、排版引擎 |
| D6 | 论文 AI 问答是否进 MVP？ | 不进 MVP；V1 提供契约草案 | AI 接口、成本、上下文 |
| D7 | 词库是否跨论文共享？ | 数据模型支持按用户聚合；MVP 展示按论文筛选 | `user_vocabulary`、查重 |
| D8 | 是否需要 Zotero 集成？ | 不做；URL/DOI 导入覆盖基础场景 | 外部集成 |

### 11.2 架构与实施新增（3 项）

| 编号 | 问题 | 默认假设 | 影响 |
| --- | --- | --- | --- |
| A1 | 生产部署环境的 GPU 与内存规格？ | 解析走 CPU（4 核 16GB 起步）；无 GPU 也能验收 | 解析档位、是否可能启用 MinerU、并发 |
| A2 | 目标并发与文件上限是否接受“≤10 活跃用户、≤50MB/≤500 页”？ | 按此做容量与限流默认值 | Nginx/容器资源、限流阈值 |
| A3 | 阅读页“全文搜索”是否接受 MVP 仅前端搜索已加载章节，服务端全文检索延后到 V1？ | 接受；不新增搜索 API | PRD 11.4 的实现范围 |

---

## 12. 架构决策记录索引

| ADR | 主题 | 状态 |
| --- | --- | --- |
| ADR-001 | 文档解析器选型（Docling / GROBID / MinerU） | 已出 v1，结论待 PoC 与许可证复核后批准 |
| ADR-002（建议后续） | 任务队列选型（RQ vs Celery/Dramatiq） | 本文件 2.2.1 已给出结论；是否单独立 ADR 由负责人决定 |
| ADR-003（建议后续） | 认证模式（JWT vs 单用户） | 依赖 D2 决策，届时补记 |

---

## 13. 变更记录

| 版本 | 日期 | 变更 | 作者 |
| --- | --- | --- | --- |
| v1.0 | 2026-12-08 | 首版：技术栈决策、模块边界、核心时序、图片结构、错误边界与幂等、部署架构 | 项目架构设计师 |

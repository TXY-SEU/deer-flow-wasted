# Plan A（修订）：基于 PR URL 的 API 驱动分析服务 — 测试建议报告自动回传

## 0. 需求说明（本次修订重点）

| 项 | 要求 |
|----|------|
| **触发方式** | 启动业务服务后，通过 **HTTP API** 传入 **Git PR 链接**，一次请求触发完整流程。 |
| **执行环境** | **不依赖 DeerFlow Agent 沙箱、不依赖 Docker 沙箱** 完成拉取与分析；逻辑在 **Gateway 同进程或可调用到的 Python 服务层** 内执行（普通进程 + 临时目录或纯 HTTP）。 |
| **输出** | API **回传测试建议报告**（推荐 Markdown + 可选 JSON 字段），可含摘要、影响范围、风险与可执行测试清单。 |
| **与 DeerFlow 关系** | 复用 **配置与模型工厂**（`config.yaml` 模型、`create_chat_model`）、可选复用 **Prompt/Skill 文档** 作为分析模板；**不**把本流程绑在 `bash`/`read_file` 沙箱工具链上。 |

---

## 1. 需求抽象

| API 输入 | API 输出 |
|----------|----------|
| `pr_url`（GitHub / GitLab Merge Request 等） | **测试建议报告**：业务背景摘要、Diff 要点、影响范围、风险、**分层的测试建议**（单测 / 集成 / E2E / 手工回归） |

可选扩展字段：`include_diff_excerpt`、`max_files`、`language` 等。

---

## 2. 总体架构（API 优先）

```
客户端 POST { pr_url }
        │
        ▼
┌──────────────────────────────────────────────────────────────┐
│ Gateway：`POST /api/pr-review/analyze`（或异步 `.../jobs`）      │
└──────────────────────────────────────────────────────────────┘
        │
        ▼
┌──────────────────────────────────────────────────────────────┐
│ ① PrSourceAdapter（纯 API 或 服务端 git，二选一/可配置）          │
│    • 优先：GitHub/GitLab **REST API** 拉取 diff、文件列表、      │
│      可选 blob 内容（无容器、无 Agent 沙箱）                     │
│    • 备选：宿主机 `git` 浅克隆到 **系统临时目录**（仍非 Docker 沙箱）│
│    → 产出结构化上下文：files[]、patch 文本、元数据               │
└──────────────────────────────────────────────────────────────┘
        │
        ▼
┌──────────────────────────────────────────────────────────────┐
│ ② ReportGenerator（服务端直接调 LLM）                           │
│    • 使用 `deerflow.models.factory.create_chat_model` 或        │
│      与 Gateway 已加载的 `get_app_config()` 一致                  │
│    • System/User 内容由 **Skill 同源 Markdown 模板** 或         │
│      `reference/OUTPUT_TEMPLATE.md` 拼装                       │
│    • 多轮可选：先摘要再测例（同一进程内 chain，非 LangGraph 必选）  │
└──────────────────────────────────────────────────────────────┘
        │
        ▼
┌──────────────────────────────────────────────────────────────┐
│ ③ HTTP 响应：`{ "report_markdown": "...", "meta": {...} }`      │
│    异步模式：`202 + job_id` → `GET .../jobs/{id}` 取报告         │
└──────────────────────────────────────────────────────────────┘
```

**说明**：

- **LangGraph / Lead Agent**：本方案**可不启动**对话图即可完成闭环；若希望与现有 Ultra 子代理能力一致，可在 **ReportGenerator 内** 用 **`DeerFlowClient`** 或 HTTP 调 LangGraph —— 仍属于「服务端编排」，**不**要求 PR 文件出现在沙箱路径下。
- **Docker**：仅指「部署 DeerFlow 后端用的容器」；**功能本身不依赖「在容器里再启一个 sandbox 容器」**。

---

## 3. 推荐目录与新增代码

### 3.1 Gateway API（入口）

| 路径 | 类型 | 说明 |
|------|------|------|
| **`backend/app/gateway/routers/pr_review.py`** | 新建 | 定义路由：`POST /api/pr-review/analyze`；可选 `POST /api/pr-review/jobs`、`GET /api/pr-review/jobs/{job_id}` |
| **`backend/app/gateway/app.py`** | 修改 | `app.include_router(pr_review.router, prefix="/api/pr-review", tags=["pr-review"])` |

**请求/响应示例（同步）**：

```http
POST /api/pr-review/analyze
Content-Type: application/json

{ "pr_url": "https://github.com/org/repo/pull/42" }
```

```json
{
  "ok": true,
  "pr_url": "...",
  "report_markdown": "# PR 测试建议\n...",
  "meta": { "files_changed": 12, "provider": "github" }
}
```

### 3.2 业务核心模块（与沙箱解耦）

建议独立包，便于单测与复用 DeerFlow 配置：

| 路径 | 类型 | 说明 |
|------|------|------|
| **`backend/app/pr_review/__init__.py`** | 新建 | 包初始化 |
| **`backend/app/pr_review/schemas.py`** | 新建 | Pydantic：`AnalyzeRequest`、`AnalyzeResponse`、`PrSnapshot`（files、diff_text、base/head sha） |
| **`backend/app/pr_review/github_client.py`** | 新建 | GitHub REST：`GET /repos/{o}/{r}/pulls/{n}`、`.../files`、`Accept: application/vnd.github.diff` 等；**仅用 HTTPS + Token** |
| **`backend/app/pr_review/gitlab_client.py`** | 新建 | （可选）GitLab MR API 等价实现 |
| **`backend/app/pr_review/url_parser.py`** | 新建 | 解析 `pr_url` → provider + owner/repo/number |
| **`backend/app/pr_review/fetcher.py`** | 新建 | **`fetch_pr_snapshot(pr_url) -> PrSnapshot`**：内部选 GitHub/GitLab API；可选分支走 **subprocess git** 浅克隆到 `tempfile.TemporaryDirectory()` |
| **`backend/app/pr_review/prompts.py`** | 新建 | 将 `PrSnapshot` 压缩为 LLM 上下文（截断大 diff、按文件切片摘要） |
| **`backend/app/pr_review/report_generator.py`** | 新建 | **`generate_report(snapshot, ...) -> str`**：调用 `create_chat_model`，流式或非流式生成 Markdown 报告 |
| **`backend/app/pr_review/config.py`** | 新建 | 可选：`PR_REVIEW_ALLOWED_HOSTS`、`PR_REVIEW_MAX_DIFF_CHARS`、`PR_REVIEW_MODEL`（覆盖默认模型名） |

**环境变量**（`.env`）：

- `GITHUB_TOKEN` / `GITLAB_TOKEN`：访问私有 PR。
- 与现有 DeerFlow **共用** `config.yaml` 中的模型；若需专用低成本模型，可在 `pr_review/config` 中单独指定。

### 3.3 与 Skill 文档对齐（可选但推荐）

分析章节结构可与聊天 Skill 共用，便于人工与 API 输出一致：

| 路径 | 类型 | 说明 |
|------|------|------|
| **`skills/public/pr-diff-analysis/SKILL.md`** | 维护 | 描述分析维度（供人工会话）；API 侧 **`report_generator`** 可 **读取同目录 `reference/OUTPUT_TEMPLATE.md`** 拼进 system prompt |
| **`skills/public/pr-diff-analysis/reference/OUTPUT_TEMPLATE.md`** | 维护 | 报告骨架：摘要 / 业务理解 / Diff 影响 / 测试建议 / 风险 |
| **`skills/public/pr-diff-analysis/reference/RISK_RUBRIC.md`** | 维护 | 风险分级，供 prompt 引用 |

API **不加载 LangGraph Skill 管道**，仅 **读取磁盘 Markdown 作为提示词片段**（`Path(__file__).resolve().parents[...]` 指向 repo `skills/...`）。

### 3.4 测试代码

| 路径 | 类型 | 说明 |
|------|------|------|
| **`backend/tests/test_pr_review_fetcher.py`** | 新建 | Mock `httpx`/`requests`，测 URL 解析、GitHub JSON 映射 |
| **`backend/tests/test_pr_review_api.py`** | 新建 | `TestClient` 测 `POST /api/pr-review/analyze`，Mock `fetch_pr_snapshot` + `generate_report` |
| **`backend/tests/test_pr_review_generator.py`** | 新建 | Mock LLM，断言输出含「测试建议」等章节标题 |

### 3.5 配置与文档

| 路径 | 类型 | 说明 |
|------|------|------|
| **`backend/docs/PR_REVIEW_API.md`** | 新建 | OpenAPI 补充说明、鉴权（建议 API Key 或内网）、限流 |
| **`.env.example`** | 修改 | 增加 `GITHUB_TOKEN` 等与 PR API 相关说明 |

**鉴权建议**：该接口会带出代码片段，生产环境应加 **Gateway 层 API Key** 或 **mTLS**，不在本文展开实现细节。

---

## 4. 端到端流程（API 视角）

1. 客户端调用 **`POST /api/pr-review/analyze`**，body 含 **`pr_url`**。
2. **`url_parser`** 校验 host 在白名单内（防 SSRF）。
3. **`fetcher.fetch_pr_snapshot`**：  
   - **GitHub**：用 token 调 Pulls API + diff；大 PR 可只拉 **files 列表 + 每文件 patch 截断**。  
   - 若配置为 **git 模式**：`git clone --depth 1` + `fetch` PR ref 到 **系统 temp**，生成 patch 后删除目录。
4. **`prompts.build_messages(snapshot)`** 组装 user content（含模板要求的章节指引）。
5. **`report_generator.generate_report`**：单次或两轮 LLM 调用，得到 **Markdown 报告**。
6. 返回 **`report_markdown`**；若 **异步**：任务入队（内存/redis），`GET` 轮询取同一结构。

---

## 5. 安全与资源（服务端）

| 项 | 建议 |
|----|------|
| SSRF | 仅允许 `github.com`、`gitlab.com` 及配置的自托管域名 |
| Token | 只读权限；不写日志正文 |
| 体积 | `max_diff_chars`、单文件 patch 上限；超大 PR 返回 `partial: true` 并在报告中声明 |
| 恶意代码 | **不执行** PR 内脚本；仅文本 diff 与静态文件内容 |

---

## 6. 实施阶段小结

| 阶段 | 交付物 |
|------|--------|
| **P1** | `app/pr_review/*` + `POST /api/pr-review/analyze`（GitHub API + 同步报告） |
| **P2** | GitLab、异步 Job、API Key 鉴权 |
| **P3** | 与 `OUTPUT_TEMPLATE.md` 完全对齐的 JSON Schema 字段（便于 CI 解析） |

---

## 7. 与原 Plan A 的差异一览

| 原方案 | 修订后 |
|--------|--------|
| 依赖 Agent **沙箱** bash/clone | **服务端** GitHub/GitLab **HTTP API** 或宿主机 temp **git** |
| 通过聊天 + Tool 触发 | **独立 REST API**，请求体 `pr_url`，响应 **测试建议报告** |
| Gateway 可选 | **Gateway 为必选入口**（或可拆微服务，接口契约相同） |

---

*文档版本：API 驱动、无沙箱/Docker 沙箱依赖；与 DeerFlow 配置与模型层兼容。*

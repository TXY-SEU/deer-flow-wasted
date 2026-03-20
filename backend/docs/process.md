# PR Review API 流程（PR URL → 报告返回）

## 如何启动测试

1. 项目根目录准备 `.env`（如 `OPENAI_API_KEY`、可选 `GITHUB_TOKEN`）和 `config.yaml`（至少一个模型 + `default_model`）。
2. 启动 Gateway：`cd backend` → `uv run uvicorn app.gateway.app:app --host 0.0.0.0 --port 8001`。
3. 测试同步：`POST http://localhost:8001/api/pr-review/analyze`，Body `{"pr_url": "https://github.com/owner/repo/pull/1"}`。
4. 测试异步：`POST http://localhost:8001/api/pr-review/submit`，Body `{"tasks": [{"pr_url": "https://...", "callback_url": "https://你的回传地址"}]}`，完成后服务会向 `callback_url` POST 报告；`GET http://localhost:8001/api/pr-review/jobs/{job_id}` 查状态。

---

## 调用入口

- **HTTP**: `POST /api/pr-review/analyze`，Body: `{"pr_url": "https://github.com/owner/repo/pull/N"}`
- **模块**: `backend/app/gateway/routers/pr_review.py`

---

## 1. 路由层

| 函数 | 文件 | 作用 |
|------|------|------|
| `analyze_pr(req)` | `routers/pr_review.py` | 接收 `AnalyzeRequest`；调 `fetch_pr_snapshot` → `generate_test_report`；异常转 400/502/500；返回 `AnalyzeResponse` |

---

## 2. 拉取 PR 数据（无沙箱，纯 HTTP）

| 函数 | 文件 | 作用 |
|------|------|------|
| `fetch_pr_snapshot(pr_url)` | `app/pr_review/fetcher.py` | 解析 URL → 调 GitHub 拉取 → 返回 `PrSnapshot` |
| `parse_github_pr_url(pr_url)` | `app/pr_review/url_parser.py` | 校验 host（仅 github.com）、解析 owner/repo/pull_number；非法则 `ValueError` |
| `fetch_github_pr(parsed)` | `app/pr_review/github_api_fetcher.py` | 顺序请求：① GET `/repos/{o}/{r}/pulls/{n}` 取 title/body/base/head；② GET `/compare/{base}...{head}` 取 merge_base；③ GET `/pulls/{n}/files` 分页取文件列表与每文件 `patch`；将各文件 patch 拼成 `diff_text`，与 files 摘要一起填入 `PrSnapshot` |

---

## 3. 生成报告（本进程 LLM）

| 函数 | 文件 | 作用 |
|------|------|------|
| `generate_test_report(snapshot)` | `app/pr_review/report_generator.py` | 同步函数；在 `asyncio.to_thread` 中执行。解析模型名（`PR_REVIEW_MODEL` 或 `config.default_model` 或首模型）→ `create_chat_model`；组装 system（默认 + 可选 `skills/.../OUTPUT_TEMPLATE.md`）与 user（title/body/files_summary/diff_text）；`model.invoke([SystemMessage, HumanMessage])` → 取 `content` 作为 `report_markdown` |

---

## 4. 返回

- `AnalyzeResponse(ok=True, pr_url, report_markdown, meta)` 由 FastAPI 序列化为 JSON。

---

## 数据流概览

```
POST body.pr_url
  → parse_github_pr_url          (url_parser)
  → fetch_github_pr              (github_api_fetcher: 3 次 GitHub REST)
  → PrSnapshot
  → generate_test_report         (report_generator: get_app_config, create_chat_model, invoke)
  → report_markdown string
  → AnalyzeResponse
```

---

## 异步多任务 + 回调（Plan B）

- **POST /api/pr-review/submit**  
  Body: `{"tasks": [{"pr_url": "...", "callback_url": "https://..."}, ...]}`（1～50 条）  
  → 为每条创建 job（job_store），`asyncio.create_task(process_one_job(job_id))`  
  → 立即返回 `{"job_ids": ["...", ...]}`

- **GET /api/pr-review/jobs/{job_id}**  
  → 查 job 状态与结果（pending | running | completed | failed）

- **后台 worker**（`worker.process_one_job`）  
  信号量限并发（默认 3）→ `fetch_pr_snapshot` → **deerflow pr_analyzer_agent 图**（4 节点，见下）→ `set_job_completed` → **POST 报告到该任务的 callback_url**。

- **pr_analyzer_agent**（深度嵌入 deerflow，按 SKILL.md）  
  - **位置**: `packages/harness/deerflow/agents/pr_analyzer/`  
  - **Skill**: 各节点从 `get_skills_root_path()/public/pr-diff-analysis/SKILL.md` 读取全文作 system prompt。  
  - **图**: LangGraph 四节点 — `parse_diff_node`（Step 1）→ `assess_impact_node`（Step 2）→ `generate_tests_node`（Step 3）→ `write_output_node`（Step 4）；使用 `deerflow.models.create_chat_model`。  
  - **注册**: `langgraph.json` 中 `"pr_analyzer_agent": "deerflow.agents.pr_analyzer:make_pr_analyzer_agent"`；Gateway worker 通过 `get_pr_analyzer_graph().invoke({pr_url, snapshot, ...})` 同进程调用。

---

## 流程与函数一览

| 阶段 | 函数 | 文件 |
|------|------|------|
| 同步入口 | `analyze_pr` | `routers/pr_review.py` |
| 异步入口 | `submit_tasks`, `get_job_status` | `routers/pr_review.py` |
| 拉取 PR | `fetch_pr_snapshot`, `parse_github_pr_url`, `fetch_github_pr` | `fetcher.py`, `url_parser.py`, `github_api_fetcher.py` |
| 同步报告 | `generate_test_report` | `report_generator.py` |
| 异步任务 | `add_job`, `get_job`, `set_job_*` | `job_store.py` |
| 异步执行 | `process_one_job`, `_run_pr_analyzer` | `worker.py` |
| 回调 | `post_report` | `callback_client.py` |
| Agent 图 | `build_graph`, `make_pr_analyzer_agent`, `get_pr_analyzer_graph` | `pr_analyzer/graph.py`, `__init__.py` |
| Agent 节点 | `parse_diff_node`, `assess_impact_node`, `generate_tests_node`, `write_output_node` | `pr_analyzer/nodes.py` |
| Agent 状态 | `PrAnalyzerState` | `pr_analyzer/state.py` |

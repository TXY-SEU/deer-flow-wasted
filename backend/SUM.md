# DeerFlow Backend 内部原理与学习笔记（SUM）

本文基于 `backend/` 与 `packages/harness/deerflow/` 核心代码阅读整理，按**数据流**与**模块职责**组织，标出关键函数、原理与输入输出，便于对照源码学习。

---

## 1. 双进程架构与职责划分

| 进程 | 入口 | 职责 |
|------|------|------|
| **LangGraph Server** | `langgraph.json` → `graphs.lead_agent` | Agent 对话、流式输出、线程状态、工具执行、沙箱、子代理 |
| **Gateway (FastAPI)** | `app.gateway.app:create_app` | 模型列表、MCP/Skills 配置、Memory 读写、上传、Artifacts、IM 渠道等 **REST API** |

前端经 Nginx 访问：**Web UI + `/api/langgraph/*` → LangGraph**；**`/api/*`（非 langgraph）→ Gateway**。

**要点**：MCP 工具只在 **LangGraph 进程**里通过 `get_cached_mcp_tools()` 注入 Agent；Gateway 只改 `extensions_config.json`，LangGraph 侧按文件 mtime 失效缓存重新加载。

---

## 2. LangGraph 图入口：`make_lead_agent`

| 项目 | 说明 |
|------|------|
| **位置** | `packages/harness/deerflow/agents/lead_agent/agent.py` → **`make_lead_agent(config: RunnableConfig)`** |
| **注册** | `backend/langgraph.json`：`"lead_agent": "deerflow.agents:make_lead_agent"` |
| **输出** | LangChain **`create_agent(...)`** 返回的可运行 Agent（图） |

### 2.1 输入：`config["configurable"]`（运行时）

| 键 | 含义 |
|----|------|
| `thread_id` | 由 LangGraph 上下文注入；**沙箱路径、上传目录**都依赖它 |
| `model_name` / `model` | 覆盖默认模型 |
| `thinking_enabled`, `reasoning_effort` | 思考链/推理档位 |
| `is_plan_mode` | 是否挂载 Todo 中间件（`write_todos`） |
| `subagent_enabled`, `max_concurrent_subagents` | 是否暴露 `task` 工具及每轮并发上限 |
| `agent_name` | 自定义 Agent：影响 `load_agent_config`、**按 Agent 分文件记忆** |
| `is_bootstrap` | 创建自定义 Agent 流程：最小工具集 + `setup_agent` |

### 2.2 内部关键步骤

1. **`_resolve_model_name` / `load_agent_config`**：解析最终模型名；自定义 Agent 可指定 `model`、`tool_groups`。
2. **`create_chat_model(...)`**（`deerflow/models/factory.py`）  
   - **输入**：`name`, `thinking_enabled`, `reasoning_effort`  
   - **输出**：`BaseChatModel` 实例（按 `config.yaml` 的 `use` 反射具体类）。
3. **`get_available_tools(...)`**（`deerflow/tools/tools.py`）  
   - **输入**：`model_name`, `groups`, `subagent_enabled`, `include_mcp`  
   - **输出**：`list[BaseTool]` = 配置中的社区工具 + 内置工具 +（可选）MCP + `tool_search`。
4. **`apply_prompt_template(...)`**（`lead_agent/prompt.py`）  
   - **输出**：完整 system prompt（含 Skills 摘要、记忆片段、子代理说明、工作目录约定等）。
5. **`_build_middlewares(...)`** → 与 `create_agent(..., middleware=..., state_schema=ThreadState)` 组装。

### 2.3 Bootstrap 分支

`is_bootstrap=True` 时：工具为 `get_available_tools(...) + [setup_agent]`，prompt 仅 `available_skills={"bootstrap"}`，用于「通过对话创建自定义 Agent」流程。

---

## 3. 状态模式：`ThreadState`

**位置**：`packages/harness/deerflow/agents/thread_state.py`

在 LangChain `AgentState` 上扩展：

| 字段 | 类型/Reducer | 含义 |
|------|--------------|------|
| `sandbox` | `SandboxState` | `sandbox_id`，供 Provider 取真实沙箱 |
| `thread_data` | `ThreadDataState` | `workspace_path`, `uploads_path`, `outputs_path`（物理路径） |
| `title` | str | 会话标题（TitleMiddleware 写入） |
| `artifacts` | `merge_artifacts` | 产出文件路径列表，合并去重 |
| `todos` | list | 计划模式下的待办 |
| `uploaded_files` | list[dict] | 上传文件元数据 |
| `viewed_images` | `merge_viewed_images` | 路径 → base64/mime，供多模态 |

---

## 4. 中间件链（执行顺序 = 列表顺序）

**Lead Agent** 在 `agent.py` 中组装的顺序逻辑如下（注释中有设计说明）。

### 4.1 基础运行时：`build_lead_runtime_middlewares()`

**位置**：`agents/middlewares/tool_error_handling_middleware.py` → **`build_lead_runtime_middlewares`**

实际顺序（Lead）：

1. **ThreadDataMiddleware**  
2. **UploadsMiddleware**（仅 Lead；Subagent 无上传注入）  
3. **SandboxMiddleware**  
4. **DanglingToolCallMiddleware**（补全缺失的 ToolMessage，避免模型看到「悬空」tool_calls）  
5. **ToolErrorHandlingMiddleware**（工具异常 → 错误 ToolMessage，不断图）

#### ThreadDataMiddleware

| 函数 | 输入 | 输出/副作用 |
|------|------|-------------|
| `before_agent(state, runtime)` | `runtime.context["thread_id"]` | `{"thread_data": {workspace_path, uploads_path, outputs_path}}`；`lazy_init=True` 时只算路径、不建目录 |
| `_create_thread_directories` | `thread_id` | `Paths.ensure_thread_dirs` 创建磁盘目录 |

#### UploadsMiddleware

| 函数 | 原理 |
|------|------|
| `before_agent` | 从当前 HumanMessage 的 `additional_kwargs.files` 读新上传列表，拼 **`<uploaded_files>...</uploaded_files>`**  prepend 到最后一条用户消息，模型从而知道可访问文件路径 |

#### SandboxMiddleware

| 函数 | 输入 | 输出 |
|------|------|------|
| `before_agent` | `lazy_init=False` 时 | `acquire(thread_id)` → `{"sandbox": {"sandbox_id": ...}}` |
| `after_agent` | state/context 中的 sandbox | `provider.release(sandbox_id)`（本地 Provider 常为 no-op） |

**懒加载**：默认 `lazy_init=True`，首次需要沙箱的工具调用时再 acquire（由工具侧通过 Provider 触发）。

### 4.2 Lead 专用中间件（接在上面的后面）

| 中间件 | 关键作用 | 关键 API |
|--------|----------|----------|
| **SummarizationMiddleware** | 上下文过长时摘要压缩 | LangChain 内置；参数来自 `summarization` 配置 |
| **TodoMiddleware** | `is_plan_mode` 时注入 `write_todos` | `_create_todo_list_middleware` |
| **TitleMiddleware** | 首轮对话后异步生成标题 | 写 `state["title"]` |
| **MemoryMiddleware** | 回合结束后把过滤后的消息丢进 **内存更新队列** | `get_memory_queue().enqueue(...)`；见 `agents/memory/` |
| **ViewImageMiddleware** | 模型支持 vision 时把已查看图片注入上下文 | 依赖 `supports_vision` |
| **DeferredToolFilterMiddleware** | `tool_search` 开启时隐藏 deferred 工具 schema | 与 MCP 延迟加载配合 |
| **SubagentLimitMiddleware** | 单轮 `task` 调用数截断到 `max_concurrent` | 防止超额并行 |
| **LoopDetectionMiddleware** | 检测重复工具调用环路并中断 | 防死循环 |
| **ClarificationMiddleware**（**必须最后**） | 拦截 `ask_clarification`，发 **interrupt** 让用户在 UI 作答 | `wrap_tool_call` → `Command` 中断 |

#### ClarificationMiddleware 原理简述

- **输入**：即将执行的 `ask_clarification` 的 `ToolCallRequest`  
- **输出**：不执行原工具，返回 **`Command`** 带格式化问题文案，图在 LangGraph 侧 **暂停**，用户回复后继续。

---

## 5. 配置系统：`AppConfig`

**位置**：`deerflow/config/app_config.py`

| 函数 | 输入 | 输出 |
|------|------|------|
| **`AppConfig.resolve_config_path()`** | `DEER_FLOW_CONFIG_PATH` 或 cwd 下 `config.yaml` | `Path` |
| **`AppConfig.from_file()`** | YAML 路径 | `AppConfig` Pydantic 模型；内联调用各子配置 `load_*_from_dict` |
| **`get_app_config()`** | — | 进程内单例（首次加载后缓存；Gateway 启动时强制加载） |

配置项包括：`models`, `sandbox`, `tools`, `tool_groups`, `skills`, `extensions`, `tool_search`, `checkpointer` 等；**环境变量**在 YAML 里 `$VAR` 形式由 `resolve_env_variables` 替换。

---

## 6. 工具系统：`get_available_tools`

**位置**：`deerflow/tools/tools.py` → **`get_available_tools`**

| 组成部分 | 来源 |
|----------|------|
| 社区/沙箱工具 | `config.tools` 每条 `use` → `resolve_variable` 得到 `BaseTool` 实例 |
| 内置 | `present_file_tool`, `ask_clarification_tool` |
| 子代理 | `subagent_enabled` 时加入 **`task_tool`** |
| 视觉 | `supports_vision` 时加入 `view_image_tool` |
| MCP | `ExtensionsConfig.from_file()` + **`get_cached_mcp_tools()`**；若 `tool_search.enabled`，MCP 工具进 **DeferredRegistry**，模型只看到 **`tool_search`** 单工具，通过搜索再展开真实工具名 |

**输出**：扁平 `list[BaseTool]` 交给 `create_agent`。

---

## 7. 沙箱子系统

### 7.1 抽象

| 类/函数 | 文件 | 职责 |
|---------|------|------|
| **`SandboxProvider`** | `sandbox/sandbox_provider.py` | `acquire(thread_id) -> sandbox_id`, `get(sandbox_id) -> Sandbox`, `release` |
| **`get_sandbox_provider()`** | 同上 | 单例；`resolve_class(config.sandbox.use, SandboxProvider)` |
| **`Sandbox`** | `sandbox/sandbox.py` | `execute_command`, `read_file`, `write_file`, `list_dir` 等（具体实现因 Provider 而异） |

### 7.2 本地实现：`LocalSandboxProvider`

**位置**：`sandbox/local/local_sandbox_provider.py`

- **`acquire`**：全局单例 `LocalSandbox("local")`，所有线程共享同一逻辑沙箱 ID `"local"`。  
- **`release`**：空操作（故意不销毁，便于多轮复用）。

Docker/K8s 类 Provider 在 community 包中，按线程或 Pod 隔离。

### 7.3 沙箱工具（bash / 读写文件）

**位置**：`deerflow/sandbox/tools.py`

工具内部典型流程：

1. 从 **`ToolRuntime`** 取 `state["thread_data"]`、`state["sandbox"]`。  
2. **`get_sandbox_provider().get(sandbox_id)`** 得 `Sandbox`。  
3. 路径：用户可见 **`/mnt/user-data/workspace|uploads|outputs`** 与 **`/mnt/skills`**；在 Local 模式下映射到 `thread_data` 下物理目录 + 仓库 `skills/`。

**输入**：自然语言/路径参数；**输出**：命令 stdout 或文件内容字符串（或结构化错误）。

---

## 8. 子代理：`task` 与 `SubagentExecutor`

### 8.1 `task_tool`

**位置**：`deerflow/tools/builtins/task_tool.py` → **`task_tool`**

| 参数 | 含义 |
|------|------|
| `description` | 短标签（日志/UI） |
| `prompt` | 交给子代理的任务全文 |
| `subagent_type` | `general-purpose` \| `bash` |
| `max_turns` | 可选，覆盖配置 |

**流程**：

1. **`get_subagent_config(subagent_type)`** → `SubagentConfig`（system_prompt、allowed tools、timeout…）。  
2. 合并 **`get_skills_prompt_section()`** 到子代理 system prompt。  
3. **`get_available_tools(..., subagent_enabled=False)`** — **不包含 `task`**，避免递归。  
4. **`SubagentExecutor(..., sandbox_state, thread_data, thread_id)`** — **与子线程共享同一沙箱与目录**。  
5. **`execute_async`** → 后台线程池跑子图；主工具内 **轮询** `get_background_task_result`，期间 **`get_stream_writer()`** 发 `task_started` / `task_running` / `task_completed` 等 **SSE 自定义事件**。  
6. **返回**：子代理最终一条 AI 文本（字符串），作为 **ToolMessage 内容** 回到 Lead。

### 8.2 `SubagentExecutor`

**位置**：`deerflow/subagents/executor.py`

| 方法 | 输入 | 输出 |
|------|------|------|
| **`_create_agent`** | — | `create_agent`（与子代理 middleware：`build_subagent_runtime_middlewares`，**无 Uploads、无 Dangling**） |
| **`_build_initial_state`** | `task: str` | `messages=[HumanMessage(task)]` + 透传 `sandbox`/`thread_data` |
| **`_aexecute`** | 同上 | `astream(..., stream_mode="values")` 收集最后 AIMessage 为 `result`；更新全局 `_background_tasks[task_id]` |

**线程模型**：`_scheduler_pool` + `_execution_pool`（各 max_workers=3），超时由 `config.timeout_seconds` 控制。

---

## 9. Skills

| 函数 | 文件 | 输入 | 输出 |
|------|------|------|------|
| **`load_skills`** | `skills/loader.py` | `skills_path`, `enabled_only` | `list[Skill]`，遍历 `public/`、`custom/` 下所有 `SKILL.md` |
| **`parse_skill_file`** | `skills/parser.py` | 路径 | 元数据 + 正文 |
| **`get_skills_prompt_section` / `apply_prompt_template`** | `lead_agent/prompt.py` | — | 仅 **启用** 的 Skill 摘要进 system prompt（按需压缩，避免一次塞满上下文） |

启用状态来自 **`extensions_config.json`**（与 Gateway PUT skills 同步）。

---

## 10. Memory

| 组件 | 文件 | 作用 |
|------|------|------|
| **MemoryMiddleware** | `middlewares/memory_middleware.py` | `after_agent`：`_filter_messages_for_memory` 去掉 tool 中间态与纯上传占位，再 `enqueue` |
| **队列 / 异步更新** | `agents/memory/queue.py`, `updater.py` | 防抖、LLM 抽事实与用户画像，写入 JSON |
| **Prompt 注入** | `agents/memory/prompt.py` | `apply_prompt_template` 时读取磁盘缓存注入 |

---

## 11. MCP

| 函数 | 文件 | 说明 |
|------|------|------|
| **`initialize_mcp_tools`** | `mcp/cache.py` | 异步拉取所有启用 MCP Server 的工具列表并缓存 |
| **`get_cached_mcp_tools`** | 同上 | 同步侧调用；若 `extensions_config` mtime 变则 **`reset` 重载** |
| **`get_mcp_tools`** | `mcp/tools.py` | 实际连接 stdio/SSE/HTTP 客户端 |

OAuth 等见 `mcp/oauth.py`、`mcp/client.py`。

---

## 12. Checkpointer

**位置**：`agents/checkpointer/async_provider.py` → **`make_checkpointer`**

| `config.type` | 实现 |
|---------------|------|
| `memory` | `InMemorySaver` |
| `sqlite` | `AsyncSqliteSaver` |
| `postgres` | `AsyncPostgresSaver` |

LangGraph Server 启动时挂接，负责 **多轮对话消息持久化**；与 Memory（跨会话长期记忆）不同。

---

## 13. Gateway API（与 Agent 的关系）

**位置**：`app/gateway/app.py` 挂载路由：`models`, `mcp`, `skills`, `memory`, `uploads`, `artifacts`, `agents`, `suggestions`, `channels` 等。

- **上传文件**：写入线程目录；前端再在发消息时带 `files` 元数据 → **UploadsMiddleware** 注入。  
- **Skills/MCP 开关**：写 **`extensions_config.json`**；下次 Agent 拉工具或读 Skills 时生效。

---

## 14. 内嵌客户端：`DeerFlowClient`

**位置**：`deerflow/client.py`

- **不启 LangGraph HTTP**：进程内再次调用 **`create_chat_model` + `get_available_tools` + `_build_middlewares` + `apply_prompt_template` + `ThreadState`** 组出与 Lead 等价的 Agent。  
- **`chat` / `stream`**：直接 `invoke` / `astream_events`，返回结构与 Gateway 对齐的 dict（列表类 API 走同一套业务逻辑读写配置与文件）。

注意：**无 checkpointer 时多轮不连续**，`thread_id` 仍用于目录隔离。

---

## 15. 端到端：用户发一条消息到看到回复

1. 前端 POST/stream 到 **LangGraph**（thread_id + configurable）。  
2. **Checkpointer** 恢复历史 `messages`。  
3. **`make_lead_agent`** 按 configurable 选模型、工具、中间件。  
4. **before_agent 链**：建/补 `thread_data`、注入上传说明、（可选）占沙箱。  
5. **模型**生成 AIMessage（可能含 `tool_calls`）。  
6. **Tool 节点**：各工具读 `runtime.state` / `context`；沙箱工具经 **Provider**；`task` 启子图共享沙箱；错误经 **ToolErrorHandlingMiddleware** 变 ToolMessage。  
7. **Clarification** 命中则 **interrupt**，等待用户。  
8. 多轮直到模型不再调用工具或达到递归上限。  
9. **after_agent**：Title、Memory 入队、（可选）释放沙箱。  
10. 流式 chunk 经 LangGraph SSE 到前端；Artifacts 路径进入 `state["artifacts"]` 供 Gateway 下载列表展示。

---

## 16. 建议阅读顺序（源码）

1. `langgraph.json`  
2. `agents/lead_agent/agent.py`（`make_lead_agent`）  
3. `agents/thread_state.py`  
4. `agents/middlewares/tool_error_handling_middleware.py`（基础链）  
5. `sandbox/middleware.py` + `sandbox_provider.py` + `sandbox/tools.py`  
6. `tools/tools.py` + 任选一社区工具配置  
7. `tools/builtins/task_tool.py` + `subagents/executor.py`  
8. `lead_agent/prompt.py`（`apply_prompt_template`）  
9. `skills/loader.py`  
10. `config/app_config.py`  
11. `app/gateway/app.py` + 关心的 router  
12. `client.py`（可选）

---

*文档随代码迭代可能略有出入，以仓库实际实现为准。*

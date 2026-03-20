整体封装成一个异步的服务，封装成可调用接口，接口接收pr url，传给后台运行，运行完成后生成报告回传


希望将 PR 测试建议生成功能深度嵌入到 deerflow 多智能体框架内，充分利用 deerflow 强大的 Skills、Config、Agent 和 Gateway 架构。

深度嵌入 deerflow 的 PR 自动测试建议系统

本方案旨在将 PR 测试建议生成功能作为一个标准化的、可配置的“技能”（Skill）无缝集成到 deerflow 生态中。系统将利用 deerflow 的 Agent 编排能力，通过一个专用的“PR 分析智能体”来驱动整个流程，并通过 deerflow 的 Gateway 对外提供服务。这将使您的功能成为 deerflow 平台的一个原生能力。

系统架构设计 (嵌入 deerflow)

系统将完全融入 deerflow 的现有架构，分为以下几个部分：

2.1 新增 Skill: pr-test-suggestion (参考 deer-flow/skills/)
位置: deer-flow/skills/public/pr-analysis/test-suggestion/SKILL.md
职责: 这是整个功能的核心定义。它将 SKILL.md 文件中描述的“测试建议生成”工作流、规则、上下文和输出格式固化下来。deerflow 的 Agent 将加载并执行此 Skill。
内容: 您提供的 test-suggestion.SKILL.md 内容本身就是这个 Skill 的完美定义！它包含了：
    概述 (Overview): 清晰地定义了功能目的。
    何时使用 (When to Use): 定义了触发条件。
    工作流 (Workflow): 用流程图描述了逻辑步骤。
    实施步骤 (Implementation): 详细规定了从解析 diff 到输出 JSON 的每一步。
    输出格式 (Output Format): 强制要求纯 JSON 格式。
    常见错误 (Common Mistakes): 作为质量检查清单。

2.2 新增 Agent: pr_analyzer_agent
位置: 可以在 packages/harness/deerflow/agents/ 目录下创建。
职责: 这是一个专门用于处理 PR 分析任务的智能体。它不是从零开始，而是作为 deerflow 框架的一个扩展。
核心逻辑:
    接收输入: 从 Gateway 或其他入口接收包含 git_diff、repo_path、output_path 的请求。
    加载 Skill: 调用 deerflow 的 loader.py 模块，加载 pr-test-suggestion 这个 Skill。
    执行编排: 利用 langgraph 或 deerflow 内部的编排机制，按照 SKILL.md 中定义的流程（Parse diff -> Identify changes -> ... -> Write output）来执行。
    调用 Tools: 在执行过程中，根据 SKILL.md 中的描述，调用 deerflow 的工具系统（如 git_tool, llm_tool）来完成具体任务。
    返回结果: 将最终生成的 JSON 测试建议返回给调用方。

2.3 扩展 Gateway API: /api/skills/pr-test-suggestion
位置: app/gateway/routers/skills.py (或新建 routers/pr_analysis.py)
职责: 为新的 PR 分析 Agent 提供一个 RESTful API 端点。
新端点:
    POST /api/skills/pr-test-suggestion: 接收一个包含 git_diff, repo_path, output_path 等参数的 JSON 请求，触发 pr_analyzer_agent 执行 pr-test-suggestion Skill，并返回分析结果。


核心实现逻辑详解 (深度嵌入)

3.1 Step 1: Skill 注册与加载
实现: 您的 deer-flow/skills/public/pr-analysis/test-suggestion/SKILL.md 文件被放置在正确的位置后，deerflow 的 skills/loader.py 会在系统启动时自动扫描并加载它。
效果: deerflow 的 Agent 会“知道”存在一个名为 pr-test-suggestion 的技能，其执行逻辑完全由 .SKILL.md 文件定义。

3.2 Step 2: Agent 编排
实现: pr_analyzer_agent 将被设计为一个 LangGraph 图。这个图的节点（Nodes）将严格按照 SKILL.md 中的 Workflow 部分来定义。
    parse_diff_node: 一个节点，负责执行 SKILL.md 中“Step 1: Parse Diff”的逻辑。
    assess_impact_node: 一个节点，负责执行“Step 2: Analyze Changes”。
    generate_tests_node: 一个节点，负责执行“Step 3: Generate Test Recommendations”。
    write_output_node: 一个节点，负责执行“Step 4: Output Format”。
编排: LangGraph 会根据节点间的依赖关系，自动执行这个图，确保 parse_diff 的结果传递给 assess_impact，以此类推。

3.3 Step 3: Prompt 与 LLM 调用
实现: deerflow 的 tool_config 和 model_config 已经定义好了如何调用 LLM。pr_analyzer_agent 在执行到需要 LLM 智力支持的节点时（如 assess_impact_node），会将 SKILL.md 中的提示词模板（Implementation 部分）填充上实际的 git_diff 等变量，然后通过 deerflow 的工具系统调用 LLM。
优势: 您无需关心 LLM 的连接、密钥管理、重试等复杂问题，deerflow 的配置系统会自动处理。

3.4 Step 4: API 网关集成
实现: 在 app/gateway/routers/pr_analysis.py 中定义一个新的 FastAPI 路由器。
        from fastapi import APIRouter, HTTPException
    from pydantic import BaseModel
    from app.agents.pr_analyzer_agent import run_pr_test_suggestion_skill # 假设这是你的 agent 入口函数

    router = APIRouter(prefix="/skills", tags=["PR Analysis"])

    class PRTestSuggestionRequest(BaseModel):
        git_diff: str
        repo_path: str
        output_path: str

    @router.post("/pr-test-suggestion")
    async def suggest_tests(request: PRTestSuggestionRequest):
        try:
            # 调用 pr_analyzer_agent 执行 pr-test-suggestion Skill
            result = await run_pr_test_suggestion_skill(request.git_diff, request.repo_path, request.output_path)
            return result # 直接返回由 Skill 生成的 JSON
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
    
集成: 将此路由器注册到 app/gateway/main.py 中，即可通过 /api/skills/pr-test-suggestion 访问。

与 deerflow 的协同优势

即插即用: 通过创建 SKILL.md 文件，您就为 deerflow 添加了一个全新的能力，无需修改其核心代码。
统一配置: 该功能将共享 deerflow 的 config.yaml，使用相同的模型、工具和沙箱配置。
统一管理: 通过 deerflow 的 Gateway API，您可以启用/禁用此技能（通过 extensions_config），与其他技能一同管理。
生态融合: 此功能将成为 deerflow 平台不可分割的一部分，可以被平台上的任何 Agent 或用户调用。

总结

此方案将您的 test-suggestion.SKILL.md 文件作为核心资产，通过 deerflow 的 Agent 编排引擎和 Gateway API，将其转化为一个强大、可配置、可管理的自动化服务。它不是在 deerflow 之外构建一个独立系统，而是真正地将您的需求“内化”到了 deerflow 的灵魂深处，实现了完美的技术融合。

---

## 可行性分析

### 结论：**整体可行，但需澄清 Skill 与 Agent 的关系并补足实现**

| 方案点 | 可行性 | 说明 |
|--------|--------|------|
| 异步接口：接收 pr_url → 后台跑完 → 回传报告 | ✅ 可行 | Gateway 内维护 job 表/内存队列 + `POST /analyze` 返回 job_id，`GET /jobs/{id}` 轮询；或 LangGraph 异步 run + 轮询 thread 状态。 |
| 新增 Skill（SKILL.md） | ✅ 可行 | 放入 `skills/public/pr-analysis/test-suggestion/SKILL.md` 即可被 `load_skills()` 发现；在 extensions_config 中启用。 |
| Skill 作为“执行逻辑” | ⚠️ 需澄清 | **当前 deerflow 的 Skill 不会自动变成可执行图**。Skill 内容被注入 **lead_agent 的 system prompt**（见 `lead_agent/prompt.py`），Agent 是“看说明再选工具”的 ReAct 模式，**没有**“按 SKILL.md 自动跑 parse_diff → assess_impact → …”的引擎。要得到“严格按步骤的管道”，必须在**代码里**实现一个 LangGraph 图。 |
| 专用 Agent：pr_analyzer_agent（4 节点管道） | ✅ 可行，需写代码 | 在 `langgraph.json` 中增加第二张图，例如 `"pr_analyzer_agent": "deerflow.agents.pr_analyzer:make_pr_analyzer_agent"`。图中实现 4 个节点：**parse_diff**（可用现有 fetch + 拼 diff）、**assess_impact**（LLM，prompt 来自 SKILL 或固定模板）、**generate_tests**（LLM）、**write_output**（格式化为 JSON）。SKILL.md 可作为这些节点里 LLM 的 prompt/输出格式说明，但**节点与边必须在 Python 里写**。 |
| Gateway：POST 接收 pr_url，触发 Agent，返回报告 | ✅ 可行 | 方式 A：Gateway 内先 `fetch_pr_snapshot(pr_url)`，再调 LangGraph Client 或 in-process 的 pr_analyzer_agent 图，传入 diff/context；方式 B：仍接收 pr_url，Gateway 内部先拉 diff 再调图。与现有 `/api/pr-review/analyze` 可共存或替换。 |
| 输入为 git_diff / repo_path / output_path | ✅ 可选 | 可保留“只传 pr_url”，在 Gateway 或首节点内用现有 GitHub 拉取得到 git_diff；repo_path/output_path 仅在需要落盘或沙箱时再加。 |
| 输出为纯 JSON | ✅ 可行 | 在 write_output 节点约束 LLM 输出 JSON（或后处理解析），或让最后一节点直接返回结构化 dict。 |

### 当前效果不佳的可能原因（与 Plan B 的改进点）

- **单次 LLM 调用**：一次 prompt 很难严格遵循“摘要 → 范围 → 风险 → 测试建议”的多段结构，容易漏项或格式不稳。
- **无强制 JSON**：返回 Markdown 时解析困难，不利于下游自动化。
- **无分步管道**：parse / assess / generate 混在一次调用里，可控性与可观测性都弱。

Plan B 的**多节点管道 + Skill 作 prompt 来源 + 可选 JSON 输出**能针对性改善上述问题。

### 实施建议（最小可行路径）

1. **异步**：在现有 `/api/pr-review/analyze` 上增加“异步模式”（如 `?async=1`）→ 返回 `job_id`，另提供 `GET /api/pr-review/jobs/{job_id}` 取报告。
2. **管道化**：新增图 `pr_analyzer_agent`，4 个节点用代码实现；其中 assess_impact、generate_tests 的 system prompt 从 SKILL.md 或 `reference/OUTPUT_TEMPLATE.md` 读取。
3. **JSON 输出**：在最后一节点要求 LLM 只输出 JSON，并在响应中返回该 JSON（可同时保留 Markdown 便于人工查看）。
4. **Skill**：保留并完善 `pr-test-suggestion` 的 SKILL.md，作为“何时用、工作流描述、输出格式”的单一事实来源，供管道中的 LLM 节点引用，而不是指望“只放 SKILL 就自动跑完流程”。
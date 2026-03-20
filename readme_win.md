# DeerFlow 2.0 — Windows 运行指南

本文档对应官方 README 中依赖 **Linux / macOS + `make` + Bash** 的流程，在 **仅 Windows** 环境下的等价操作说明，便于你完整体验 Web 界面、多智能体、Skills、Sandbox、Gateway、可选 MCP / IM 等能力。

---

## 一、项目里都在跑什么？

| 组件 | 默认端口 | 作用 |
|------|----------|------|
| **Frontend** (Next.js) | 3000 | 浏览器里的主界面 |
| **Gateway** (FastAPI) | 8001 | 模型列表、Skills、上传文件等 API |
| **LangGraph** | 2024 | Agent 编排与对话流 |
| **Nginx（或 Docker 内反代）** | **2026** | 统一入口（**请始终用浏览器打开 http://localhost:2026**） |

官方 `make dev` / `make docker-start` 最终都是把上述服务拉齐，并通过 2026 对外提供服务。

---

## 二、前置环境（Windows）

### 2.1 必装（任选一种运行方式时按表准备）

| 工具 | 版本要求 | 说明 |
|------|----------|------|
| **Docker Desktop** | 当前稳定版 | **最推荐**：免装本机 Nginx、少踩路径坑；需开启 **WSL2 后端**（安装向导默认会配） |
| **Node.js** | **22+** | 仅「本机开发模式」需要 |
| **pnpm** | 任意近期版 | `npm install -g pnpm` |
| **Python** | 用于跑脚本 | 3.12+；本机开发时后端用 **uv** 管理 |
| **uv** | 最新 | https://docs.astral.sh/uv/getting-started/installation/ |
| **Nginx** | 任意稳定版 | **仅本机开发**需要；也可用 **Git Bash 跑官方脚本**（见下文） |

### 2.2 校验（不依赖 make）

在仓库根目录打开 **PowerShell**：

```powershell
cd D:\Projects\agent\deer-flow   # 改成你的实际路径

python scripts\check.py
```

- 若走 **Docker 路线**：`check.py` 里 Node/pnpm/uv/nginx 不全通过也**可以**，容器里会装好依赖。
- 若走 **本机开发**：需按提示补全 Node 22+、pnpm、uv、**nginx**。

### 2.3 初始化配置（等价 `make config`）

若还没有 `config.yaml` / `.env`：

```powershell
python scripts\configure.py
```

会生成：

- 根目录 `config.yaml`（从 `config.example.yaml` 复制）
- 根目录 `.env`（从 `.env.example`）
- `frontend\.env`

若提示「配置文件已存在」则跳过此步，直接编辑已有文件即可。

---

## 三、配置模型与密钥（必做）

1. 编辑 **`config.yaml`**：至少配置一个 `models` 条目，并设置 **`default_model`** 为其中某个 `name`。示例见官方 README / 仓库内 `config.example.yaml`。
2. 编辑 **`.env`**：填入对应 API Key，例如：
   - `OPENAI_API_KEY`（或你在 yaml 里用 `$XXX` 引用的变量名）
   - 搜索类工具常用：`TAVILY_API_KEY`、`INFOQUEST_API_KEY`、`JINA_API_KEY` 等（按你启用的工具填写，见 `.env.example`）

配置加载失败时，可查看 `logs\langgraph.log`、`logs\gateway.log`（本机开发）或 Docker 日志。

---

## 四、方式 A（推荐）：Docker Desktop 开发模式

适合：**不想装本机 Nginx**、希望与 Linux 文档行为一致、并体验 **Docker 沙箱**（`config.yaml` 里使用容器类 Sandbox 时，本机需有 Docker）。

### 4.1 准备 `extensions_config.json`

若根目录没有该文件，在 PowerShell 中执行：

```powershell
cd D:\Projects\agent\deer-flow
if (-not (Test-Path extensions_config.json)) {
  if (Test-Path extensions_config.example.json) {
    Copy-Item extensions_config.example.json extensions_config.json
  } else {
    "{}" | Out-File -Encoding utf8 extensions_config.json
  }
}
```

### 4.2（可选）预拉 Sandbox 镜像

首次使用 **容器沙箱** 时会更快：

```powershell
docker pull enterprise-public-cn-beijing.cr.volces.com/vefaas-public/all-in-one-sandbox:latest
```

（等价官方 `make docker-init`。）

### 4.3 设置工程根路径并启动

**必须**设置 `DEER_FLOW_ROOT` 为仓库根目录的**绝对路径**（Docker Compose 里挂载线程目录、Skills 等会用到）：

```powershell
cd D:\Projects\agent\deer-flow
$env:DEER_FLOW_ROOT = "D:\Projects\agent\deer-flow"   # 改成你的路径，建议无末尾反斜杠

cd docker
docker compose -p deer-flow-dev -f docker-compose-dev.yaml up --build -d frontend gateway langgraph nginx
```

说明：

- 一般 **`config.yaml` 为本地沙箱**（如 `LocalSandboxProvider`）时，只启动 **frontend、gateway、langgraph、nginx** 即可（与官方 `make docker-start` 一致）。
- 若你配置了 **Provisioner + K8s** 模式，还需要 Kubernetes 与额外服务；普通 Windows 体验可先用本地/Docker 沙箱，不必上 K8s。

### 4.4 若前端构建因 pnpm 缓存路径报错

Compose 里挂载了本机 pnpm store。若报错，可指定一个本机目录，例如：

```powershell
$env:PNPM_STORE_PATH = "$env:USERPROFILE\.pnpm-store"
# 可先新建目录: New-Item -ItemType Directory -Force $env:PNPM_STORE_PATH
docker compose -p deer-flow-dev -f docker-compose-dev.yaml up --build -d frontend gateway langgraph nginx
```

### 4.5 访问与日志

- 浏览器打开：**http://localhost:2026**
- 查看日志：

```powershell
cd D:\Projects\agent\deer-flow\docker
docker compose -p deer-flow-dev -f docker-compose-dev.yaml logs -f
```

仅看某一服务：

```powershell
docker compose -p deer-flow-dev -f docker-compose-dev.yaml logs -f frontend
docker compose -p deer-flow-dev -f docker-compose-dev.yaml logs -f gateway
docker compose -p deer-flow-dev -f docker-compose-dev.yaml logs -f langgraph
```

### 4.6 停止

```powershell
cd D:\Projects\agent\deer-flow\docker
$env:DEER_FLOW_ROOT = "D:\Projects\agent\deer-flow"
docker compose -p deer-flow-dev -f docker-compose-dev.yaml down
```

---

## 五、方式 B：Docker 生产模式（等价 `make up` / `make down`）

与开发模式不同：使用 **`docker/docker-compose.yaml`**，镜像与挂载策略偏生产。

在仓库根目录：

```powershell
cd D:\Projects\agent\deer-flow

# 可按需设置（与官方 deploy 脚本一致）
$env:DEER_FLOW_HOME = "D:\Projects\agent\deer-flow\backend\.deer-flow"
$env:DEER_FLOW_REPO_ROOT = "D:\Projects\agent\deer-flow"
$env:DEER_FLOW_CONFIG_PATH = "D:\Projects\agent\deer-flow\config.yaml"
New-Item -ItemType Directory -Force $env:DEER_FLOW_HOME | Out-Null

docker compose -p deer-flow -f docker\docker-compose.yaml up --build -d
```

停止并删除容器：

```powershell
docker compose -p deer-flow -f docker\docker-compose.yaml down
```

访问仍为：**http://localhost:2026**。

---

## 六、方式 C：完全本机开发（不跑业务 Docker，仅本机进程）

适合：已安装 **Node 22+、pnpm、uv、nginx**，且希望热重载改前后端代码。

### 6.1 安装依赖（等价 `make install`）

```powershell
cd D:\Projects\agent\deer-flow\backend
uv sync

cd D:\Projects\agent\deer-flow\frontend
pnpm install
```

### 6.2 四个终端分别启动（顺序建议如下）

**终端 1 — LangGraph**

```powershell
cd D:\Projects\agent\deer-flow\backend
$env:NO_COLOR = "1"
uv run langgraph dev --no-browser --allow-blocking
```

等待 **2024** 端口就绪。

**终端 2 — Gateway**

```powershell
cd D:\Projects\agent\deer-flow\backend
$env:PYTHONPATH = "."
uv run uvicorn app.gateway.app:app --host 0.0.0.0 --port 8001 --reload --reload-include="*.yaml" --reload-include=".env"
```

**终端 3 — 前端**

```powershell
cd D:\Projects\agent\deer-flow\frontend
pnpm run dev
```

**终端 4 — Nginx（需已加入 PATH）**

从官网下载 Windows 版 Nginx 并解压，把 `nginx.exe` 所在目录加入 PATH，然后在**仓库根目录**：

```powershell
cd D:\Projects\agent\deer-flow
mkdir -Force logs | Out-Null
nginx -g "daemon off;" -c "D:/Projects/agent/deer-flow/docker/nginx/nginx.local.conf" -p "D:/Projects/agent/deer-flow"
```

路径请改成你的实际路径（配置里使用正斜杠较省心）。

### 6.3 更省事的一键启动（Git Bash）

若已安装 **Git for Windows**，且本机已有 **nginx**：

```bash
cd /d/Projects/agent/deer-flow
bash scripts/serve.sh --dev
```

Ctrl+C 会尝试结束子进程（与官方 `make dev` 一致）。

### 6.4 停止本机服务

关闭各终端窗口，或在任务管理器中结束 `nginx`、`node`、`uvicorn`、`langgraph` 相关进程。

---

## 七、按模块体验功能（在 http://localhost:2026）

| 能力 | 如何体验 |
|------|----------|
| **多智能体 / 规划 / Sub-agents** | 对话里选用 **Ultra** 等模式（界面中与子代理相关的选项）；复杂任务会自动拆解 |
| **Skills** | 侧边或设置中浏览 Skills；让模型做「写报告、做幻灯片、网页」等会触发对应 Skill |
| **Sandbox** | `config.yaml` 的 `sandbox.use`：本地执行 / Docker 容器执行；Docker 模式需本机 Docker 可用 |
| **搜索与抓取** | 配置 Tavily / InfoQuest / Jina 等 Key 后，在任务中使用联网搜索类能力 |
| **长期记忆** | `config.yaml` 里 `memory.enabled: true` 并按文档配置；你当前若关闭则跨会话不记 |
| **上传文件** | 界面附件上传，依赖 Gateway；工作目录在沙箱内 `uploads/` / `workspace/` 等（见官方文档） |
| **MCP Server** | 阅读 `backend/docs/MCP_SERVER.md`，在配置中挂载 MCP；用于扩展工具 |
| **IM（Telegram / Slack / 飞书）** | 按 `README_zh.md` 配置 `channels` 与 `.env`；需各平台 Bot Token，与 Web 共用同一后端 |
| **Claude Code 联动** | 本机安装 Node 后：`npx skills add https://github.com/bytedance/deer-flow --skill claude-to-deerflow`，在 Claude Code 里用 `/claude-to-deerflow`（需 DeerFlow 已在 2026 可访问） |

---

## 八、内嵌 Python Client（可选）

不启动完整 Web 也可在 Python 里调用（需已 `uv sync` 且能加载同一套 `config.yaml`）：

```python
from deerflow.client import DeerFlowClient

client = DeerFlowClient()
response = client.chat("你好", thread_id="demo")
```

详见官方 README「内嵌 Python Client」与 `backend/packages/harness/deerflow/client.py`。

---

## 九、常见问题（Windows）

1. **2026 无法访问**  
   确认 Nginx（本机或 Docker 内）已启动，且 3000 / 8001 / 2024 未被防火墙拦截。

2. **`make config-upgrade` 没有 make**  
   脚本为 Bash：`scripts/config-upgrade.sh`。可在 **WSL** 或 **Git Bash** 中执行，或对照 `config.example.yaml` 手动合并新字段。

3. **Docker 下修改 `config.yaml` 不生效**  
   Gateway/LangGraph 带 `--reload`，一般会自动重载；若异常可 `docker compose ... restart gateway langgraph`。

4. **仅 WSL 里开发**  
   在 WSL Ubuntu 里 `git clone` 后可直接按官方 Linux 文档使用 `make`，与 Windows 本机浏览器访问 `localhost:2026` 通常可直接互通（WSL2 + Docker Desktop 注意端口转发即可）。

---

## 十、命令对照速查

| 官方 Make 目标 | Windows 等价操作 |
|----------------|------------------|
| `make config` | `python scripts\configure.py` |
| `make check` | `python scripts\check.py` |
| `make install` | `backend`: `uv sync`；`frontend`: `pnpm install` |
| `make docker-init` | `docker pull enterprise-public-cn-beijing.cr.volces.com/vefaas-public/all-in-one-sandbox:latest` |
| `make docker-start` | 设置 `DEER_FLOW_ROOT` 后，`docker compose -p deer-flow-dev -f docker\docker-compose-dev.yaml up --build -d frontend gateway langgraph nginx` |
| `make docker-stop` | 同上目录 `docker compose ... down` |
| `make up` / `make down` | `docker compose -p deer-flow -f docker\docker-compose.yaml up -d` / `down` |
| `make dev` | Git Bash: `bash scripts/serve.sh --dev`；或见第六节四终端手动启动 |

按 **方式 A** 完成配置后打开 **http://localhost:2026**，即可按第七节逐项体验各模块。祝使用顺利。

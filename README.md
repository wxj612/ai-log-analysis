# AI 日志分析与故障定位平台

面向运维工程师的 AI 日志分析与故障定位平台。通过 SSH 批量采集服务器日志，自动解析、聚类异常模式，调用大模型生成根因推断与处置建议，输出可检索、可导出的分析报告。

## 技术栈

| 层 | 技术 |
|---|---|
| 后端 | Python 3.11 + FastAPI + SQLAlchemy 2.0 (async) + asyncpg |
| 前端 | React 18 + TypeScript + Vite + Ant Design 5 + TanStack Query |
| 数据库 | PostgreSQL 16 |
| 采集 | asyncssh（SSH 批量拉取） |
| 调度 | APScheduler（cron 定时巡检） |
| AI | OpenAI SDK（兼容接口） |
| 加密 | Fernet 对称加密（凭证存储） |
| 认证 | JWT (PyJWT) + passlib |

## 功能

- **运维概览大盘**：展示主机在线健康率、近 7 天异常与突增趋势、高频异常模式 Top 榜
- **主机与凭证管理**：登记 SSH 主机与密码/多行 PEM 私钥凭证，Fernet (MultiFernet) 加密存储，支持单台与批量连通性测试
- **主机组与日志源**：按主机组组织主机，绑定日志路径、行数范围与时间窗口过滤
- **批量日志采集**：支持全组或按主机选择采集，SSE 实时弹窗展示各主机采集进度，支持失败主机一键重试
- **日志解析与在线调试**：6 种内置解析规则（含兼容 Epoch/可读本地时间/ISO8601/CLF 的 Squid 访问日志规则），支持自定义规则管理与在线正则调试器
- **异常聚类**：变量掩码 + 多候选二次分桶相似度聚类，自动识别异常模式与突增
- **AI 根因分析与交互追问**：异常模式全量 IP/资产脱敏后提交大模型，生成根因推断与处置建议，支持针对报告进行交互式故障追问
- **分析报告**：异常模式清单 + 主机采集明细 + 历史报告差异对比 (Diff) + 一键重新解析历史日志 + 多维日志检索与 Markdown 导出
- **定时巡检**：cron 表达式定时触发采集，支持一键立即执行与 ScheduleFire 幂等防重复
- **告警通知**：钉钉 / 飞书 / 企业微信 / Webhook，附带 AI 根因摘要，差异比对推送新增与突增异常，支持查看告警推送记录
- **账号与操作审计**：支持在线修改管理员密码、登录防爆破限流与关键操作审计日志
- **数据保留**：启动及每日定时按保留天数自动清理过期日志

## 项目结构

```
.
├── backend/
│   ├── app/
│   │   ├── api/routers/        # REST 路由（auth, hosts, host_groups, log_sources, parsing_rules, tasks, reports, ops）
│   │   ├── core/               # 配置、加密、认证
│   │   ├── db/                 # 数据库会话、种子规则
│   │   ├── models/             # 15 张数据表（assets, tasks, ops）
│   │   ├── schemas/            # Pydantic 请求/响应模型
│   │   ├── services/           # 核心服务（ssh_collector, parser, cluster, ai, orchestrator, notifier, scheduler, retention）
│   │   └── main.py             # 应用入口，组装 router + lifespan
│   ├── alembic/                # 数据库迁移
│   ├── tests/                  # 11 个测试（3 集成 + 8 单元）
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── api/                # API 客户端、端点定义、类型、hooks、SSE 流
│   │   ├── components/         # 通用组件
│   │   └── utils/              # 格式化工具
│   ├── Dockerfile              # Node 构建 + Nginx 部署
│   └── nginx.conf              # 生产反向代理 /api -> backend:8000
├── docker-compose.yml          # postgres + backend + frontend
├── .env.example                # 配置模板
└── .monkeycode/specs/          # 需求文档 + 设计文档 + 任务清单
```

## 快速开始

### Docker Compose

```bash
cp .env.example .env
# 编辑 .env，至少修改 JWT_SECRET_KEY 和 LLM_API_KEY

docker compose up -d
```

- 前端：http://localhost:8080
- 后端 API 文档：http://localhost:8000/docs
- 默认管理员：`admin` / `admin12345`

### 本地开发

**后端：**

```bash
cd backend
pip install -r requirements.txt
pip install -r requirements-dev.txt

# 使用 SQLite 快速启动（无需 PostgreSQL）
export DATABASE_URL=sqlite+aiosqlite:///./dev.db
export JWT_SECRET_KEY=dev-secret

uvicorn app.main:app --reload --port 8000
```

**前端：**

```bash
cd frontend
npm install
npm run dev
```

前端开发服务器代理 `/api` 到 `http://localhost:8000`。

## 配置

复制 `.env.example` 为 `.env` 并按需修改：

| 变量 | 说明 | 默认值 |
|---|---|---|
| `DATABASE_URL` | 数据库连接串 | postgresql+asyncpg://postgres:postgres@postgres:5432/ai_log_analysis |
| `JWT_SECRET_KEY` | JWT 签名密钥 | change-me-in-production |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | 初始管理员 | admin / admin12345 |
| `CREDENTIAL_MASTER_KEY` | 凭证加密主密钥（留空则从 JWT 密钥派生） | 空 |
| `LLM_API_KEY` | 大模型 API 密钥（自行申请） | your-api-key-here |
| `LLM_BASE_URL` | 大模型接口地址 | https://api.openai.com/v1 |
| `LLM_MODEL` | 模型名称 | gpt-4o-mini |
| `MAX_CONCURRENT_SSH` | 最大并发 SSH 连接数 | 20 |
| `COLLECTION_MAX_LINES` | 单次采集最大行数 | 20000 |
| `LOG_RETENTION_DAYS` | 日志保留天数 | 30 |
| `SIMILARITY_THRESHOLD` | 聚类相似度阈值 | 0.7 |

## API 概览

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/auth/login` | 登录获取 JWT |
| GET | `/auth/me` | 当前用户信息 |
| GET/POST/PATCH/DELETE | `/host-groups` | 主机组 CRUD |
| GET/POST/PATCH/DELETE | `/hosts` | 主机 CRUD |
| POST | `/hosts/{id}/test-connection` | 主机连通性测试 |
| GET/POST/PATCH/DELETE | `/log-sources` | 日志源 CRUD |
| GET | `/parsing-rules` | 解析规则列表 |
| POST | `/collection-tasks` | 创建采集任务 |
| GET | `/collection-tasks` | 采集任务列表 |
| GET | `/reports` | 报告列表 |
| GET | `/reports/{id}` | 报告详情 |
| GET | `/reports/{id}/log-entries` | 报告日志条目检索 |
| GET | `/reports/{id}/export` | 导出 Markdown |
| POST | `/reports/{id}/ai-analysis` | 重新运行 AI 分析 |
| GET/POST/PATCH/DELETE | `/schedules` | 定时巡检 CRUD |
| GET/POST/PATCH/DELETE | `/notification-channels` | 通知渠道 CRUD |
| POST | `/notification-channels/{id}/test` | 渠道测试 |
| GET | `/audit-logs` | 审计日志 |

完整接口文档见运行后的 `/docs`（Swagger UI）。

## 测试

```bash
cd backend
pytest -v
```

测试使用 SQLite + aiosqlite，无需 PostgreSQL。包含 3 个集成测试（完整流水线：采集 -> 解析 -> 聚类 -> AI -> 报告）和 8 个单元测试（解析器、聚类器、AI 服务、加密等）。

## 开发状态

- [x] 后端完整实现（15 张表、8 个服务、8 组 API 路由、11 个测试全部通过）
- [x] 前端 API 层（客户端、端点、类型、hooks、SSE 流）
- [ ] 前端页面组件（App 路由 + 8 个页面：登录、主机、日志源、采集、报告、巡检、渠道、审计）

## 文档

- 需求文档：`.monkeycode/specs/2026-12-07-ai-log-analysis/requirements.md`
- 设计文档：`.monkeycode/specs/2026-12-07-ai-log-analysis/design.md`
- 任务清单：`.monkeycode/specs/2026-12-07-ai-log-analysis/tasklist.md`

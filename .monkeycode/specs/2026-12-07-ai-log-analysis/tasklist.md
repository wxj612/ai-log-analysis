# 需求实施计划

- [ ] 1. 搭建工程骨架与容器编排
  - 创建 `backend/`、`frontend/`、`docker-compose.yml`、`.env.example` 目录与文件结构
  - 后端依赖固定：FastAPI、SQLAlchemy 2.0、Alembic、asyncpg、asyncssh、APScheduler、openai、pydantic-settings、python-jose、passlib、cryptography
  - `docker-compose.yml` 编排 PostgreSQL 16、backend、frontend，前端对外单端口反向代理 `/api` 至 backend:8000
  - 后端配置读取 `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`、`CREDENTIAL_MASTER_KEY`、`MAX_CONCURRENT_SSH`、`BATCH_SIZE`、`HOST_TIMEOUT_SECONDS`、`LOG_RETENTION_DAYS`，`.env.example` 写入占位符
  - 对应设计文档「部署架构」「配置约定」

- [ ] 2. 实现数据模型与迁移
  - [ ] 2.1 定义 ORM 模型与索引
    - 建 `users`、`host_groups`、`hosts`、`parsing_rules`、`log_sources`、`collection_tasks`、`task_host_results`、`log_entries`、`abnormal_patterns`、`analysis_reports`、`schedules`、`notification_channels`、`alert_records`、`audit_logs` 共 14 张表
    - 建 `task_host_results(task_id, host_id)` 唯一索引、`log_entries(task_id, level)` 与 `message` trigram GIN 索引、`abnormal_patterns(task_id, count DESC)`、`schedules(schedule_id, fire_time)` 幂等唯一约束
    - 对应设计文档「Data Models」
  - [ ] 2.2 初始化 Alembic 迁移
    - 配置异步迁移环境并生成初始 revision
    - 编写建表后的索引与触发器脚本，异常级别统一大写写入
  - [ ] 2.3 数据模型单元测试
    - 校验唯一索引生效、必填字段约束与级联删除行为

- [ ] 3. 实现配置加载与凭证加解密
  - 用 `pydantic-settings` 加载环境变量并做必填校验
  - 用 `cryptography` Fernet 实现 `CredentialCipher`，支持 `encrypt`/`decrypt` 与 `key_version` 记录
  - 解密失败时抛出业务异常并在主机详情接口省略凭证字段，对应需求 2.2、2.3

- [ ] 4. 实现认证、鉴权与审计
  - 实现登录接口签发 HS256 JWT，密码用 passlib 哈希校验，对应需求 9.1
  - 实现令牌依赖注入中间件，无效令牌返回 401，对应需求 9.2、9.3
  - 实现审计日志写入，记录操作时间、操作类型与目标，对应需求 9.4
  - 首次启动若 `users` 表为空则创建默认管理员账号
  - [ ] 4.1 认证与鉴权单元测试
    - 覆盖登录成功、错误密码、缺失令牌、过期令牌四类场景

- [ ] 5. 实现主机组与主机管理接口
  - 实现主机组增删改查接口
  - 实现主机增删改查接口，凭证入库存密文，响应省略凭证字段，对应需求 1.1、1.3、2.1、2.2
  - 实现 SSH 连通性测试接口，5 秒内返回结果，失败时返回具体失败阶段，对应需求 1.2、1.4
  - 主机状态机：`unknown`、`ok`、`unreachable`、`auth_failed`、`read_failed`、`credential_error`

- [ ] 6. 实现解析规则与日志源管理接口
  - 预置 5 种解析规则 `syslog`、`nginx_access`、`nginx_error`、`logback_java`、`generic_iso8601` 并在迁移中写入种子数据
  - 实现解析规则自定义增删改查，含 kind、pattern、timestamp_format、level_mapping、continuation_pattern
  - 实现日志源增删改查，绑定主机组与解析规则，含 path、scope_lines、scope_minutes

- [ ] 7. 实现 SSH 日志采集器
  - 用 asyncssh 建立连接，支持密码与私钥两种认证，配置项开启 `sudo -n` 提权
  - 按行数采集执行 `tail -n N path`；按时间窗口采集先取上限行数再由本地按时间戳过滤
  - 记录单主机拉取行数与耗时，编码异常按 UTF-8 忽略非法字节并计数
  - 区分 unreachable、auth_failed、read_failed 三类错误码
  - [ ] 7.1 SSH 采集器单元测试
    - 用 asyncssh mock 覆盖按行数、按时间窗口、超时中断、权限不足四类场景

- [ ] 8. 实现解析引擎
  - 实现单行解析：正则命名分组提取 timestamp、level、source、message，级别统一映射为 DEBUG/INFO/WARN/ERROR/FATAL
  - 实现多行解析：续行按 `continuation_pattern` 归并入上方最近一条合法条目，支持 Java 堆栈
  - 未匹配行写入 `log_entries` 且 `is_parsed=false`，保留原始文本
  - 时间戳缺年份的 syslog 规则按当前年份补全
  - 对应需求 4.1、4.2、4.3、4.4
  - [ ] 8.1 解析引擎单元测试
    - 为 5 种预置规则准备样例日志，断言字段解析与堆栈归并结果
  - [ ] 8.2 解析引擎属性测试
    - 属性 6「AI 分析失败时异常结果仍可查询」的前置不变式：解析输出条目数等于输入行数减去归并行数

- [ ] 9. 实现异常聚类引擎
  - 实现变量掩码：数字串、IPv4 含端口、UUID、十六进制串、引号内容、时间戳替换为 `<*>`
  - 实现分桶与相似度合并，位置相同率不低于阈值 0.7
  - 输出 Top20 异常模式，含出现次数、涉及主机数、首末出现时间与 3 条样本
  - 5 分钟窗口内出现次数超阈值时标记突增，对应需求 5.1、5.2、5.3、5.4、5.5
  - [ ] 9.1 聚类引擎单元测试
    - 同模板不同变量断言合并为单一模式，不同模板断言不合并，验证 Top20 截断
  - [ ] 9.2 聚类引擎属性测试
    - 任意输入下各模式出现次数之和等于输入异常条目总数

- [ ] 10. 实现采集编排器与任务状态机
  - 用 `asyncio.Semaphore` 限制并发 SSH 连接数不超过 `MAX_CONCURRENT_SSH`，主机数超 `BATCH_SIZE` 时拆批串行，对应需求 8.1、8.2
  - 单主机超时按 `HOST_TIMEOUT_SECONDS` 中断并记为超时，对应需求 8.3
  - 推进任务状态 `pending → collecting → parsing → clustering → analyzing → done/partial_done/failed`，对应不变式 2
  - 采集失败主机记录原因后继续剩余主机，对应需求 3.4
  - 提供 SSE 进度接口持续推送各主机采集进度，对应需求 3.2
  - 日志条目按批次批量写入 `log_entries`
  - [ ] 10.1 编排器属性测试
    - 属性 3「并发连接数不超过上限」与属性 1「同任务每台主机至多一条 host result」

- [ ] 11. 实现 AI 分析服务
  - 用 openai SDK 兼容接口调用大模型，JSON 模式输出并用 Pydantic 校验 `root_cause`、`confidence`、`suggestions`
  - 提交前按启用的脱敏项替换主机地址、账号与域名，对应需求 6.2
  - 超时 30 秒、指数退避重试 3 次，仍失败时报告标记 `partial_done` 并保留模式结果，对应需求 6.3、6.4、不变式 6
  - 仅提交前 N 个异常模式，N 由配置决定，对应需求 6.1
  - [ ] 11.1 AI 服务单元测试
    - mock 客户端覆盖脱敏替换、输出校验、超时重试三次后降级

- [ ] 12. 实现分析报告与检索导出
  - 实现报告列表接口，按创建时间倒序，支持主机组与时间过滤，对应需求 7.1
  - 实现报告详情接口，返回异常模式与 AI 结论
  - 实现日志条目检索接口，按关键词与级别过滤，对应需求 7.2
  - 实现 Markdown 导出接口，对应需求 7.3
  - 实现对已有报告重新发起 AI 分析的接口

- [ ] 13. 实现定时巡检调度
  - 用 APScheduler 配 SQLAlchemyJobStore 持久化到 PostgreSQL
  - 按 cron 表达式创建巡检任务并计算下次触发时间，对应需求 10.1
  - 到达触发时刻自动创建采集任务并进入异常检测流程，对应需求 10.2
  - 上一次任务仍在运行态时跳过本次触发并记录跳过事件，对应需求 10.3、不变式 7
  - 停用任务后停止后续触发，对应需求 10.4
  - 服务启动时从 job 存储恢复任务

- [ ] 14. 实现异常告警通知
  - 实现差异比对：相对上一次报告首次出现的异常模式判定为新增
  - 实现钉钉、飞书、通用 Webhook 三种渠道适配器
  - 新增或突增异常时向主机组已启用渠道发送告警，突增模式标明名称与出现次数，对应需求 11.1、11.2
  - 渠道连通性验证后保存，配置密文入库，对应需求 11.3
  - 发送失败固定间隔重试 3 次并写入 `alert_records`，对应需求 11.4
  - 断言告警内容不含凭证明文，对应不变式 5

- [ ] 15. 实现日志保留清理任务
  - 按 `LOG_RETENTION_DAYS` 删除过期 `log_entries`，保留所属报告摘要，对应不变式 8
  - 以定时调度任务每日执行

- [ ] 16. 检查点 - 确保所有测试通过
  - 确保所有测试通过,如有疑问请询问用户

- [ ] 17. 搭建前端工程与布局
  - 用 Vite 初始化 React 18 + TypeScript 工程，配置 `/api` 开发代理与 `.monkeycode-ai.online` 允许域名
  - 引入 Ant Design 5 与 TanStack Query，实现登录页与带侧边导航的主布局
  - 封装请求层统一携带令牌，401 时跳转登录

- [ ] 18. 实现前端主机与配置页面
  - 主机列表、新增与编辑表单、连通性测试按钮，凭证字段仅写入不回显
  - 主机组管理页面
  - 解析规则与日志源配置页面

- [ ] 19. 实现前端采集与报告页面
  - 发起采集任务页，含主机组、日志路径、采集范围选择
  - 任务进度页，消费 SSE 展示各主机采集状态
  - 报告列表与详情页，展示 Top20 异常模式、突增标记与 AI 结论
  - 日志检索与 Markdown 导出入口

- [ ] 20. 实现前端巡检与渠道页面
  - 定时巡检任务管理页，含 cron 配置与启停开关
  - 通知渠道管理页，含类型选择与连通性测试
  - 操作审计日志页
  - [ ] 20.1 前端组件单元测试
    - 覆盖表单校验、报告详情渲染与 SSE 进度组件

- [ ] 21. 检查点 - 确保所有测试通过
  - 确保所有测试通过,如有疑问请询问用户

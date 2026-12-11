# User Instruction Memory

This file records user instructions, preferences, and teachings for reference in future interactions.

## Format

### User Instruction Entry

[User Instruction Summary]
- Date: [YYYY-MM-DD]
- Context: [Mentioned scenario or time]
- Instructions:
  - [Content of user teaching or instruction, described line by line]

### Project Knowledge Entry

[Project Knowledge Summary]
- Date: [YYYY-MM-DD]
- Context: Discovered by Agent while performing [specific task description]
- Category: [Operations & Deployment|Build Methods|Testing Methods|Troubleshooting & Debugging|Workflow & Collaboration|Environment Configuration]
- Instructions:
  - [Specific knowledge points, described line by line]

## Entries

[Git 远端配置与 MR 推送约束]
- Date: 2026-12-07
- Context: Discovered by Agent while performing 仓库远端绑定与首次文档推送
- Category: Workflow & Collaboration
- Instructions:
  - 远端仓库托管在自建 Gitea：git.cnbugs.com，SSH 端口 10022，使用 deploy key 鉴权，无 shell 访问权限
  - 创建合并请求使用 git push 的 push option：`-o merge_request.create`、`-o merge_request.title=...`、`-o merge_request.description=...`
  - push option 的值禁止包含换行字符，否则 Git 直接报错 "fatal: push options must not have new line characters"，title 与 description 必须写成单行
  - 当前环境默认未预装 SSH 客户端，首次使用 ssh/ssh-keygen/ssh-keyscan 前需执行 `DEBIAN_FRONTEND=noninteractive apt-get install -y openssh-client`
  - 首次连接新主机需先用 `ssh-keyscan -p <port> <host>` 写入 known_hosts，避免交互式 host key 确认阻塞

# API 接口说明

当前业务为共享订单池，最新精确字段约束以运行服务的 `/docs` 和 `/openapi.json` 为准。数据库时间字段通常返回无时区 UTC 字符串，客户端需明确按 UTC 解析。

## 1. 入口和认证

- `/v1`：会员客户端，由 `backend/app/api/client` 提供。
- `/admin`：运营管理后台，由 `backend/app/api/admin` 按业务拆分。
- 登录后携带 `Authorization: Bearer <access_token>`。
- 客户端与管理员令牌不能混用；刷新接口分别为 `POST /v1/auth/refresh` 和 `POST /admin/auth/refresh`。
- 登录设备、账号状态、会话版本和角色权限均由后端验证。

## 2. 客户端主路径

| 方法与路径 | 用途 |
| --- | --- |
| `POST /v1/auth/login` | 用户名、密码、device_id 登录；首次绑定设备 |
| `POST /v1/auth/refresh` | 仅刷新客户端会话 |
| `GET /v1/account/overview` | 余额、账号上限、计时任务、待结算数量、服务端时间 |
| `GET /v1/task-market` | 从真实可领取库存分散抽样，最多展示配置数量 |
| `POST /v1/task-market/{id}/claim` | 领取指定真实库存订单，提交该订单的 config_revision |
| `GET /v1/check-ins/active` | 正在计时的任务及并发名额 |
| `GET /v1/check-ins/history` | 完成、过期、取消的历史任务 |
| `GET /v1/points/ledger` | 本账号积分流水 |
| `POST /v1/points/redemptions` | 无金额参数，申请全部可用积分 |
| `GET /v1/points/redemptions` | 本账号兑换申请记录 |

市场返回每单 `id`、`duration_seconds`、`unit_points`、`points`、`config_revision`。同一列表可能包含不同配置版本的存量订单，接单必须使用所选订单的版本，不能用“全局最新版本”覆盖。

接单成功返回用户任务 `id` 与来源 `pool_order_id`；两者不是同一个编号。旧任务可能没有 `pool_order_id`。已领取库存不会重新出现在市场。

## 3. 管理后台

| 模块 | 主要接口 |
| --- | --- |
| 认证 | `POST /admin/auth/login`、`POST /admin/auth/refresh`、`GET /admin/me` |
| 会员 | `/admin/customers`、`/customers/prefix-check`、`/customers/{id}`、`/customers/{id}/sensitive` |
| 开户 | `POST /admin/customers/{id}/accounts/batch`：count、max_active_tasks、可选 start_at |
| 账号 | `/admin/accounts`、`/accounts/batch`、`/accounts/{id}/status`、`/task-limit`、`/reset-password`、`/unbind-device`、`/explain` |
| 订单配置 | `GET/PUT /admin/task-config`：时长/单价范围、market_size |
| 任务池 | `GET /admin/pool`：库存、趋势、调度状态；`PUT /admin/pool/config`：补货策略 |
| 手动补货 | `POST /admin/pool/replenish` |
| 库存管理 | `GET /admin/pool/orders`，按 AVAILABLE/CLAIMED/REMOVED 分页；`POST /admin/pool/remove` |
| 用户任务 | `GET /admin/tasks`、`POST /admin/tasks/{id}/cancel` |
| 积分 | `/admin/ledger`、`/admin/adjustments` |
| 兑换 | `/admin/points/redemptions`、`POST /admin/points/redemptions/{id}/review` |
| 运营统计 | `/admin/dashboard`、`/admin/stats/overview`、`/admin/stats/trend` |
| 系统 | `/admin/admins`、`/admin/roles`、`/admin/audit-logs`、`POST /admin/exports`（任意已登录管理员；后台导出 CSV 前先调用，写 `DATA_EXPORTED` 审计，记录导出名称与行数） |

`PUT /admin/task-config` 的新客户端应提交完整范围：`min_task_hours`、`max_task_hours`、`min_unit_points`、`max_unit_points`，以及 `market_size`。上下限为正整数，不能反向；旧固定字段只为兼容已有集成保留，不能与范围同时提交。

`PUT /admin/pool/config` 提交 `pool_target`、`pool_low`、`pool_batch`、`pool_auto`。看板的 `scheduler_state` 区分 `NEEDS_CONFIG`、`PAUSED`、`STALE`、`ERROR`、`REFILLING`、`READY`，不是服务实例总健康状态。

## 4. 幂等与错误处理

以下创建型写请求必须携带 8–128 字符 `Idempotency-Key`：指定订单领取、兼容自动领取、客户端兑换申请、后台手动补货。网络中断后保留原键和原参数重试；确认成功后才能为下一次操作生成新键。相同键不同参数返回冲突。

状态更新、审核和下架依靠事务与状态检查避免重复效果，但不能笼统声称所有写接口都具备通用幂等重放。批量开户、积分调整等请求在结果不明时应先查询审计和业务结果，避免盲目再次提交。

常见响应：

| 状态/代码 | 含义 |
| --- | --- |
| 401 | 未登录、过期、账号/会话失效；刷新失败后重新登录 |
| 403 | 身份入口或操作权限不匹配 |
| 409 `ORDER_UNAVAILABLE` | 订单已领取或下架，刷新选单 |
| 409 `ACTIVE_TASK_LIMIT` | 账号已达同时计时上限 |
| 409 `MARKET_CHANGED` | 提交的订单版本不一致 |
| 409 `REQUEST_IN_PROGRESS` | 相同幂等请求处理中，保留原键重试 |
| 409 `IDEMPOTENCY_CONFLICT` | 同一键绑定了不同请求参数 |
| 422 | 范围、数量或必填字段不合法 |

前端必须同时支持字符串 detail、包含 code/message 的 detail 和字段校验错误列表。

## 5. 兼容与停用

`GET /v1/check-ins`、`POST /v1/check-ins/claim` 为旧客户端兼容接口；自动领取也消耗真实库存，新客户端应走显式市场选单。旧任务编号直接领取入口拒绝遗留报价。

账号方案切换和月度预测接口返回 410；方案创建、发布管理已移除。不要把周期归档、历史 total_points 或内部 plan_id 解释为当前月度/累计额度。

## 6. 会员工作台与运营保障（2026-11-03）

客户端 `/v1/workspace`：

- `GET /tasks`：state=RUNNING/PENDING/COMPLETED/CANCELLED/ALL，sort=due/newest，page_no、size、start、end。
- `GET /tasks/{id}`：仅本人任务；积分流水关联、实际入账时间和取消原因。
- `GET /ledger`：direction=ALL/IN/OUT；分页前计算逐笔可用/冻结余额。筛选方向按可用积分变化，不将兑换冻结称作任务收入。
- `GET /redemptions`：分页兑换记录，含处理说明和时间。
- `POST /claim-batch`：items=[{id,config_revision}]，最多100条、不能重复；要求 Idempotency-Key。逐单返回 ok/code/message/task，成功部分提交，业务失败部分不占单；重放返回原结果。
- `POST /password`：current_password、new_password（10–128字符）；成功返回新会话并使旧会话失效。
- `GET /help`：公告、客服、设备、FAQ、最新版本、HTTPS安装包地址与更新说明。
- `GET /notifications`、`POST /notifications/read`：消息分页、未读数量；标记已读提交本次列表返回的 server_time 为 through，避免吞掉稍后产生的消息。消息从任务完成与兑换最新处理记录生成，不是外部短信推送。

日期 start/end 为北京时间自然日（包含结束日）；page_no≥1，size为1–100。新页面使用这些接口，旧版限量列表仅为兼容保留。

后台 `/admin/operations`：

- `/supply`：近一小时供单、消费、显式选单成功率/冲突率、空市场访问及最长结算延迟。
- `GET /alerts`、`POST /alerts/scan`、`POST /alerts/{id}/acknowledge`：告警列表、主动检测和确认接手；恢复由条件检测决定。
- `GET /exceptions`、`POST /exceptions/{id}/retry`：到期待入账队列及标准事务安全重试。
- `GET /batches`、`GET /batches/{id}/orders`、`POST /batches/{id}/remove`：批次快照、库存分页、下架未领取订单。
- `GET /config-history`：生成规则、补货参数、服务配置的历史前后值。
- `GET /accounts/{id}/panorama`：账号余额、设备、并发名额及最近记录；流水、兑换和审计分别检查原权限，不通过全景绕过授权。
- `POST /reconcile`：after_id游标、size≤500，逐账号检查后释放钱包锁，返回差异与下一游标。
- `GET /reconcile/history`：自动/手动批次检查结果。自动对账每分钟轮转最多100账号，差异进入告警，修复后下一轮自动恢复。
- `GET/PUT /settings`：独立暂停领取、提示、公告、客服、版本下载与告警阈值；写入要求 rule:write。

确认告警、重试结算、批次下架均必须提供 reason 并记录审计。批次下架仅作用于事务锁定时仍 AVAILABLE 的订单，已领取订单保留；启用自动补货时可能生成新批次。


## 账号密码展示

新增 `POST /admin/accounts/{id}/password/reveal`，要求 `password:read`（默认仅超级管理员），成功查看写 `ACCOUNT_PASSWORD_VIEWED` 审计，不将密码写入日志。账号列表仅返回 `password_recorded`，不返回密码或密文。会员密码在开户、管理员单个/批量重置以及会员自行修改时同步更新加密副本；旧哈希不能反推密码，返回409提示重置。管理员自身密码仍只保存哈希。

迁移 `a38c675fba10` 仅增加可空密文字段，不重置已有账号。密码加密复用 `PII_FERNET_KEY`，应保留该密钥以便解密；登录校验继续使用哈希。页面默认遮蔽密码，点击查看后60秒自动隐藏，翻页刷新及离开页面清除展示。

## 会员服务接口（2026-11-03）

后台新增 `/admin/services`：
- `GET/POST /announcements`、`PUT /announcements/{id}`：公告列表、新建、编辑与发布/下架。
- `GET /feedback`、`GET /feedback/{id}`、`POST /feedback/{id}/handle`：问题列表、详情、回复/分配/关闭。
- `GET/PUT /policy`：兑换说明、交付方式、处理时限、公开客服指引和提醒策略。
- `GET/POST /releases`、`PUT /releases/{id}`：版本列表、创建和发布/下架。
- `GET /overview`：按当前权限返回运营待办、调度心跳、供单指标和会员分析。

客户端新增 `/v1/services`：
- `GET /public-help`：登录前可读的客服指引，不返回账号资料。
- `GET /policy`、`GET /release`：服务说明及最新正式版本。
- `GET /announcements`、`GET /announcements/featured`、`POST /announcements/{id}/read`：有效公告、置顶公告及已读。
- `GET/POST /feedback`、`GET /feedback/{id}`、`POST /feedback/{id}/reply`：本人反馈与补充。
- `GET /redemptions/{id}/timeline`：本人兑换的提交、审核、完成时间线。

新建/编辑/处理接口要求 `Idempotency-Key`；公告、服务设置、版本和反馈处理要求提交当前 `revision`，过期修订返回 409。已读接口是天然幂等的状态更新。`POST /admin/adjustments` 现强制要求幂等键，调用方必须随同一次请求重试复用原键。

新增权限：`announcement:write`、`feedback:write`、`service:write`、`release:write`、`password:read`、`redemption:complete`。普通运营可维护公告与反馈，不能查看密码或调整积分。密码查看默认仅超级管理员；原账号管理权限不再隐含密码查看。

`/health/ready` 根据生成和结算最近成功扫描判断调度可用性，不再将 Redis 连通等同于 Worker 正常。首次扫描前返回降级是预期行为；应由独立外部监控检查。


## 批量开户请求重试（2026-11-04）

`POST /admin/customers/{customer_id}/accounts/batch` 必须携带 `Idempotency-Key`（8 至 128 字符）。每次新的开户操作创建一个唯一值；网络超时重试必须使用原值和原请求参数。成功重放返回同一批账号与初始凭据，不新增账号；相同键不同参数返回 409。键按后台操作人和会员隔离，接口仍每次校验 account:write 权限。后台在本地保留未确认请求参数与键，服务端重放凭据加密存储。

## 新机器开通申请

- `POST /v1/services/machine-applications`：会员提交 `phone`、`address`、整数 `quantity`，必填 `Idempotency-Key`，返回申请 id。
- `GET /v1/services/machine-applications?page_no=1`：仅返回本人记录，每页 20 条。
- `GET /admin/services/machine-applications?state=ALL&page_no=1`：需 `machine:write`，状态支持 ALL/SUBMITTED/PROCESSING/COMPLETED/REJECTED。
- `PUT /admin/services/machine-applications/{id}`：需同上权限和幂等键，提交 `status`、`note`、`revision`；未通过原因必填，已结束记录不可再次处理。

记录包含机器数量、手机号、地址、状态、处理说明、提交时间和完成时间；时间为 UTC。数据库中的手机号和地址加密保存，接口只向本人或有处理权限的后台用户解密返回。

### 任务属性和会员地区字段
- `GET/PUT /admin/task-config`：新增 `ip_lines`、`task_types` 字符串数组；PUT 未传或 null 保留当前配置，空数组清空。每类最多 500 项，每项去除首尾空格后 1–100 字符，重复项去重。与原有任务范围一起提交。
- 订单市场及任务序列化响应新增 `ip_line`、`task_type`，未配置/历史记录返回 null。属性在订单生成时锁定。
- 会员新增、更新、列表、详情响应新增 `province`（省份）、`city`（市区），各最多 100 字符。更新省略字段时保留原值，空字符串或 null 清空。

### 业务线管理接口（admin:write）
- `GET /admin/business-lines`：返回业务线列表，含 `leaders`（id、name、parent_id、level）及关联用户数。
- `POST /admin/business-lines`：提交 `name`、`leader_name`，同时创建业务线及唯一一级负责人。
- `PATCH /admin/business-lines/{id}`：提交 `name` 修改名称。
- `POST /admin/business-lines/{id}/leaders`：提交 `name`、`parent_id` 添加二级或三级负责人。
- `PATCH /admin/business-lines/{id}/leaders/{leader_id}`：提交 `name` 编辑负责人。
- `DELETE /admin/business-lines/{id}/leaders/{leader_id}`：删除无下级、无关联用户的非一级负责人。
- `DELETE /admin/business-lines/{id}`：删除无关联用户的业务线及负责人。
- 用户新增、编辑支持可空的 `business_line_id` 和 `business_leader_id`。负责人必须属于所选业务线；编辑省略字段时保留，修改或清空业务线且未传负责人时清空原负责人。用户列表返回关联 ID、业务线名称和负责人姓名。

- `PATCH /admin/task-config/attributes`：独立保存 `ip_lines` 或 `task_types`，权限为 `rule:write`。省略或 null 保留原值，空数组清空；不修改时长、单价和展示数量。仅实际变化时增加配置版本并写入审计。

## 每日签到与账号续费（2026-11-05）

- `GET /v1/account/overview` 新增 `membership`：`signin_enabled`、`signed_today`、`signin_preview_points`、`signin_rate_bps`、`signin_min_points`、`signin_max_points`、`renewal_enabled`、`renewal_fee_points`、`expires_at`（续费关闭时为 null）、`expired`；并新增 `signin_earned_points`、`renewal_spent_points` 汇总。
- `POST /v1/account/signin`：无请求体，返回 `sign_date`、`points`、`base_points`、`available_points`。错误码：`SIGNIN_DISABLED`、`SIGNIN_DONE`（409）、`ACCOUNT_EXPIRED`（409）。
- `POST /v1/account/renewals`：必须带 `Idempotency-Key`，返回 `expires_at`、`fee_points`、`available_points`。错误码：`RENEWAL_DISABLED`、`RENEWAL_INSUFFICIENT`、`RENEWAL_TOO_FAR`（超过 12 个月）。
- 领取订单与批量领取在账号到期时返回 `ACCOUNT_EXPIRED`（409）。
- `GET /admin/membership-settings`（`rule:read`）/ `PUT`（`rule:write`）：提交 `signin_enabled`、`signin_rate_bps`（1–10000）、`signin_min_points`、`signin_max_points`、`renewal_enabled`、`renewal_fee_points`、`renewal_free_days`（1–366）；保底大于封顶返回 422。响应附 `max_prepaid_months`；PUT 响应附 `accounts_started`（本次开启续费时获得首期的账号数）。
- `POST /admin/accounts/{id}/extend`（`account:write`）：提交 `days`（1–366）、`reason`（2–500 字），返回账号信息。
- `GET /admin/accounts` 新增筛选 `expiry=expired|soon`（soon 为 3 天内到期），列表与 `/explain` 返回 `expires_at`。
- 流水类型新增 `DAILY_SIGNIN`、`RENEWAL_FEE`。数据库迁移版本 `d3f81a6c2b90`，上线前需执行 `python -m alembic upgrade head`。

- 客户端 `GET /v1/workspace/ledger` 新增 `category` 筛选：`ALL` 全部、`TASK` 任务积分、`SIGNIN` 签到积分；与日期、增减方向筛选同时生效。

# 会员积分系统

当前口径：2026-11-04，共享订单池、会员工作台与运营保障版本。

客户端支持任务工作台、批量选单、分页查账、兑换详情、消息、账号与帮助；后台「运营保障中心」提供供单指标、告警、异常重试、生成批次、账号全景、自动/人工对账和版本配置。升级需执行 Alembic 至 `d6e983ab0142`。

后台按时长范围和积分单价范围生成真实订单。所有会员浏览同一个共享库存，每条订单只能被一个账号领取；领取后服务端计时，到期按订单快照发放积分。客户端离线不暂停计时。

**完成积分 = 任务时长（整数小时）× 单价（整数积分/小时）。** 没有月度次数、月度额度、累计积分上限或衰减规则。每个账号独立设置同时接单上限，默认 70。

## 从哪里开始

| 文档 | 读者与用途 |
| --- | --- |
| [客户端开发与打包](doc/客户端开发与打包.md) | Mac/Windows 打包、网页开发、图标更新、产物路径与发布限制 |
| [产品口径](doc/会员积分系统产品口径.md) | 业务对象、完整流程、状态、边界及验收口径 |
| [架构设计](doc/积分发放软件架构设计.md) | 模块、事务、并发、任务池和调度设计 |
| [后端开发](backend/README.md) | 本地启动、测试、迁移、管理员密码恢复 |
| [接口说明](doc/API接口说明.md) | 客户端与后台入口、认证、幂等、兼容接口 |
| [部署与运维](doc/实施与运维说明.md) | 部署顺序、调度模式、告警与故障处置 |
| [产品检查与验收](doc/产品检查与验收.md) | 本次修复、验证范围及未覆盖事项 |

## 目录

```text
backend/app/api/client/    客户端 API（/v1）
backend/app/api/admin/     管理后台 API（/admin，按业务拆分）
backend/app/api/           共用认证依赖、请求模型和序列化
backend/app/domain.py     账号、任务、积分、兑换事务
backend/app/pool.py        共享库存、抽样、补货与统计
backend/app/maintenance.py 可恢复的补货、结算维护任务
backend/app/worker.py      Celery Worker / Beat 任务入口
backend/alembic/           数据库迁移
apps/admin/               Vue 运营管理后台
apps/client/              Vue + Tauri 网页与桌面客户端（macOS / Windows）
```

## 本地运行（macOS / Linux）

准备 Python 3.12、Node.js 22.12+（含 npm）和已启动的 MySQL。默认使用 API 内置调度，**不需要 Docker、Redis 或 Celery**。以下各终端均从仓库根目录开始。

### 1. 首次准备后端

```bash
cd backend
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
# 仅在文件不存在时复制，保留已有配置
if [ ! -f .env ]; then cp .env.example .env; fi
```

编辑 `backend/.env`：

- `DATABASE_URL` 指向本地开发 MySQL 数据库；先在 MySQL 中创建对应数据库和用户并授权，迁移命令只负责建表，不创建数据库。不要指向生产库。
- `ADMIN_USERNAME`、`ADMIN_PASSWORD` 是首次创建管理员时使用的登录凭据。
- 保持 `AUTO_CREATE_SCHEMA=false`、`INLINE_SCHEDULER_ENABLED=true`、`INLINE_SCHEDULER_INTERVAL_SECONDS=10`。
- `CLIENT_ORIGINS` 保留模板中的本地网页和 Tauri 来源。OSS 配置仅在测试安装包上传下载时需要。

### 2. 终端一：启动后端 API

首次准备完成后，以及以后每次启动时执行：

```bash
cd backend
source .venv/bin/activate
python -m alembic upgrade head
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

API：<http://localhost:8000>；接口文档：<http://localhost:8000/docs>；就绪检查：<http://localhost:8000/health/ready>。

本地使用 `backend/.env`。如果终端曾设置 `APP_ENV_FILE`、`APP_ENV` 或 `DATABASE_URL` 等环境变量，请先检查并清除不适用于本地开发的覆盖值，避免误连生产环境。

### 3. 终端二：启动管理后台

```bash
cd apps/admin
npm ci
VITE_API_URL=http://localhost:8000 npm run dev -- --port 5173 --strictPort
```

打开 <http://localhost:5173>，使用 `backend/.env` 配置的初始管理员登录。已有管理员时，修改 `.env` 不会修改数据库里的密码；恢复方法见 [后端开发说明](backend/README.md)。

### 4. 终端三：启动客户端网页

```bash
cd apps/client
npm ci
VITE_API_URL=http://localhost:8000 npm run dev
```

打开 <http://localhost:5174>。会员账号需要先在管理后台建立会员档案并开户，不能使用管理员账号登录客户端。

### 5. 可选：运行桌面 App 开发模式

先安装 Rust/Cargo 和当前平台的原生构建工具；Mac 需 Xcode 命令行工具。停止上一步的客户端网页开发服务，再在新终端执行：

```bash
cd apps/client
npm ci
VITE_API_URL=http://localhost:8000 npm run tauri -- dev
```

Tauri 会自动启动 5174 的前端开发服务，不能与上一步重复占用端口；后端 API 仍需保持运行。桌面打包、签名与产物路径见 [客户端开发与打包](doc/客户端开发与打包.md)。

### 日常启动与停止

首次安装依赖后，日常可跳过 `npm ci` 和 `pip install`；依赖文件发生变化时再安装。三个服务分别在各自终端按 `Ctrl+C` 停止。后台的「任务配置」需要先保存生成规则和补货策略，才能自动生成库存；在「任务看板」查看检查记录和补货批次。

本地开发使用 8000（API）、5173（后台）、5174（客户端）。生产使用 4173，不使用上述开发命令，按 [生产部署操作](doc/生产部署操作.md) 配置 `backend/.env.prod` 并运行 `deploy.sh`。

## 默认库存策略

- 目标可领取库存 10,000，补货阈值 3,000，每批 1,000；后台可调整。
- 库存不高于阈值时开始分批补至目标；这不是每秒或每批的接单承诺。
- 客户端每次最多展示 100 条，独立于池子大小；展示数量范围 1–1,000。
- 展示随机抽样、不预留库存。被其他人先领取的订单会提示冲突，刷新后重新选单。
- 修改生成规则只影响新生成订单；已有库存与已领取订单保持原时长、单价及积分。

## 验证与发布边界

后端运行 `cd backend && python -m pytest`；真实 MySQL 并发测试需设置指向**独立可清空测试库**的 `TEST_MYSQL_URL`。前端分别运行 `npm run build`，后台另有 `npm test`。

CI 定义了 Windows MSI/NSIS 构建，但本地前端构建成功不等于 Windows 安装、签名或生产容量验证完成。系统维护积分兑换申请和人工完成记录，不接真实支付渠道。

### 会员服务升级

后台已增加公告管理、问题反馈处理、运营待办、积分商城和客户端发布。升级后执行 `cd backend && python -m alembic upgrade head` 并重启 API（仅 Celery 模式另重启 Worker/Beat）。在后台「积分商城」添加并上架商品、设置所需积分，再开启“开放积分兑换”后，客户端才可以提交商城兑换；关闭时服务端也会拒绝兑换请求。详见 [运维说明](doc/实施与运维说明.md)。客户端支持 `--mode test`（默认本机 API）和 `--mode prod`（默认正式域名），无需设置环境变量；`VITE_API_URL` 和 Windows CI 的 `CLIENT_API_URL` 可选覆盖默认地址。

生产站点 `https://domainexample.com` 由 `proxy-server` 的 Nginx 转发到 `app-server` 的 `10.0.0.15:4173`。部署入口为 `deploy.sh`，Nginx 配置为 `domainexample.com.conf`；首次配置、命令和双机部署说明见 [生产部署操作](doc/生产部署操作.md)。

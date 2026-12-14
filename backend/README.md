# 后端开发说明

当前模块与业务口径见[架构设计](../doc/积分发放软件架构设计.md)和[产品口径](../doc/会员积分系统产品口径.md)。后端分为客户端 `/v1` 与管理后台 `/admin` 两大 API 模块。

## 1. 本地启动

从仓库根目录进入 `backend`，建议与 CI 一致使用 Python 3.12：

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
# 仅首次配置时执行；不要覆盖已有 .env
cp .env.example .env
```

编辑 `backend/.env` 的 MySQL 连接与密钥（内置调度无需 Redis），再运行：

```bash
python -m alembic upgrade head
python -m uvicorn app.main:app --reload
```

API 默认 `http://localhost:8000`，交互式接口文档 `/docs`。从其他目录启动时应设置 Python 模块搜索路径，迁移仍建议在 `backend` 目录执行。

配置加载顺序为进程环境变量优先，随后补充 `backend/.env`。不要为了排查错误输出完整 `.env`；只核对目标库、迁移版本和必要非敏感开关。

## 2. 调度选择

**直接部署模式（无需 Docker 或 Redis）**：`INLINE_SCHEDULER_ENABLED=true`，API 独立调度补货和到期结算，默认每次完成后等待 10 秒再检查；归档、告警检查及对账各自每次完成后等待 60 秒，彼此不会因串行执行而推迟。生产环境使用服务管理器持续运行 API，启动命令不加 `--reload`。登录限流使用数据库共享计数，跨进程生效且重启不清空，不依赖 Redis。

**独立调度模式**：设置 `INLINE_SCHEDULER_ENABLED=false`，分别运行：

```bash
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
celery -A app.worker.celery_app worker --loglevel=INFO
celery -A app.worker.celery_app beat --loglevel=INFO
```

运行在独立终端或服务管理器中，Beat 只部署一个。只启动 API 且关闭内置调度时，不会自动补货或到期入账。内置模式将无外部消费者的内部扩展事件标记为 ARCHIVED，保留 30 天后分批清理；不会伪称外部投递成功。会员消息由原业务事务直接生成。

补货前必须在后台保存订单时长和单价范围。默认目标库存 10000、阈值 3000、每批 1000；保存规则本身不会立即在同一请求里生成全部库存。

## 3. 数据库迁移

```bash
python -m alembic current
python -m alembic upgrade head
python -m alembic check
```

当前迁移链最新版本为 `d6e983ab0142`。迁移是升级现有表的入口，`AUTO_CREATE_SCHEMA` 仅适用于隔离开发环境创建新表，不能替代迁移。启动时会检查模型所需的表与字段，缺失会明确提示迁移命令。

升级前备份并停用旧版本服务；完成后重启 API；仅独立调度模式需要同时重启 Worker、Beat。不要用 `alembic stamp head` 掩盖实际缺失字段，也不要通过清库修复升级问题。

MySQL 使用 `READ COMMITTED`，所有积分、接单和库存事实都由数据库事务保护。SQLite 只适合快速功能测试，不能代替 MySQL 的并发验证。

## 4. 管理员与设备

首次 API 启动会按环境配置创建初始管理员，并同步预定义角色权限。管理员已经存在后，修改 `ADMIN_PASSWORD` 不会更新其数据库密码。

需要恢复密码时，在受控的服务器终端执行：

```bash
python -m app.manage reset-admin-password --username admin
```

命令交互输入两遍密码（10–128 位），不会打印密码；成功后旧会话失效并记录审计。它不会创建不存在的管理员，也不会自动启用已禁用管理员。

会员首次登录必须携带安装标识 `device_id`；换机需后台解绑。账号重新登录后旧会话失效。客户端和管理员令牌分别在 `/v1/auth/refresh`、`/admin/auth/refresh` 刷新。

## 5. 测试

在 `backend` 目录执行：

```bash
python -m pytest
```

真实 MySQL 测试需设置 `TEST_MYSQL_URL`，并指向专用、可清空的测试数据库。**测试会创建和删除业务表，不得指向开发业务库或生产库。** 未设置时，并发测试会显示跳过，不能报告已验证 MySQL 并发。

测试覆盖账号并发上限、跨账号抢单、单任务重复结算、补货不超目标、异常重试、设备绑定、令牌隔离、积分兑换、角色权限、范围生成、时区分桶和数据库结构检查。

前端验证：

```bash
# 各自在对应目录运行
cd ../apps/admin
npm ci
npm test
npm run build
# 客户端在 apps/client 目录运行 npm ci、npm run build
```

## 6. 修改约定

- 新客户端接口放在 `app/api/client`；后台接口放在 `app/api/admin` 对应业务文件。
- API 负责参数、身份、权限和响应；跨表事务放在 `domain.py` 或明确的领域服务。
- 不让客户端路由导入后台路由。共用认证和序列化放在 API 共用模块。
- 模型变更必须有 Alembic 迁移；不要在迁移中导入未来可能变化的完整业务模型。
- 订单领取值来自库存快照，不能接受客户端传入积分作为结算依据。
- 后台与客户端登录限流独立；数据库共享计数适用于单进程和多进程，数据库异常时返回 503，不降级绕过限制。

## 客户端安装包 OSS 直传

参考 yifei 的预签名直传方式，后台「客户端发布」填写版本号后选择 EXE/MSI/ZIP 文件：浏览器计算 SHA-256，向 API 申请短期 PUT 地址，直接上传 OSS，然后 API 通过 HEAD 校验对象大小和 SHA-256 元数据，最后保存版本。文件内容不经过 API。SHA-256 由受信任的发布管理员浏览器计算，HEAD 校验不是服务端重新读取文件计算哈希。当前最大 256 MiB，可用 OSS_MAX_UPLOAD_BYTES 调低。

在 `.env` 设置 OSS_ACCESS_KEY_ID、OSS_ACCESS_KEY_SECRET、OSS_ENDPOINT、OSS_REGION、OSS_BUCKET；使用独立目录 `OSS_KEY_PREFIX=membershippoints/client/`。Endpoint 使用 HTTPS 公网地址，例如 https://oss-cn-hangzhou.aliyuncs.com。可选 OSS_PUBLIC_BASE_URL 保存自定义下载域名；实际私有对象下载通过 Bucket Endpoint 的 GET 签名，不依赖 CDN 签名。凭据不发送浏览器，也不要放进 VITE_ 环境变量。配置后重启 API。

Bucket 可以保持私有。发布账号至少需要对应目录对象的 PutObject、GetObject（含 HEAD）权限；应用不需要修改 Bucket ACL 或删除对象权限。Bucket CORS 要允许实际后台域名（开发环境例如 http://localhost:5173）、PUT 方法，以及 Content-Type、x-oss-forbid-overwrite、x-oss-meta-sha256 请求头。按需要暴露 ETag、x-oss-request-id 便于排查。不要用 wildcard origin 代替实际后台域名。

上传 key 包含版本号和随机 ID，签名强制禁止覆盖。已发布版本不能替换安装包；新内容创建新版本。上传失败可以校验上传结果或重新选择文件；关闭或放弃的上传可能形成未引用对象，可人工对照版本记录清理，不能对整个发布目录设置无差别过期删除。

客户端每次点击下载经鉴权获取新 GET 签名（默认 900 秒），未发布、测试渠道或已下架版本不允许会员申请新的下载链接；已签出的链接会在有效期结束后失效。旧客户端版本查询响应也包含可用签名下载地址。后端仅签名，不代理安装包下载。

官方说明：[预签名 URL 上传](https://www.alibabacloud.com/help/en/oss/developer-reference/upload-an-object-using-a-signed-url-generated-with-oss-sdk-for-python)、[浏览器直传授权和 CORS](https://www.alibabacloud.com/help/en/oss/developer-reference/authorize-access-6)。

本地联调记录（2026-11-04）：已按授权复用 yifei 的后端 OSS 配置，安装包目录独立为 membershippoints/client/。使用临时 ZIP 对象验证了 localhost:5173 跨域预检、V4 预签名 PUT、HEAD 大小/元数据、私有 GET 签名下载及内容 SHA-256、禁止覆盖；临时对象已删除。访问凭据只在被 Git 忽略的 backend/.env 中，未写入代码或文档。未修改共享 Bucket 的既有跨域规则。

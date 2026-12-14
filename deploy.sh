#!/usr/bin/env bash
if [ -z "${BASH_VERSION:-}" ]; then exec bash "$0" "$@"; fi
set -Eeuo pipefail
umask 077
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ACTION="${1:-restart}"
PYTHON="${DEPLOY_PYTHON:-python3.12}"
DOMAIN=domainexample.com
PORT=4173
BIND_HOST=10.0.0.15
case "$ACTION" in start|restart|stop|status|logs|check) ;; *) echo '用法: ./deploy.sh [start|restart|stop|status|logs|check]'; exit 2;; esac
[[ "$(uname -s)" == Linux ]] || { echo '仅用于 Linux 服务器'; exit 1; }
command -v "$PYTHON" >/dev/null
STATE="$ROOT/.runtime/process.json"
process() { "$PYTHON" "$ROOT/deploy/process.py" "$@" --state "$STATE"; }
case "$ACTION" in
 status)
  process status || exit $?
  if curl -fsS --max-time 3 "http://$BIND_HOST:$PORT/health/ready" >/dev/null; then
   echo '健康检查通过'
  else echo '进程存在，但尚未就绪'; exit 1; fi
  exit 0;;
 logs) mkdir -p "$ROOT/logs"; touch "$ROOT/logs/app.log"; exec tail -n 100 -F "$ROOT/logs/app.log";;
esac
command -v flock >/dev/null
exec 9>"$ROOT/.deploy.lock"
flock -n 9 || { echo '已有部署或启停操作正在运行'; exit 1; }
if [[ "$ACTION" == stop ]]; then process stop; exit $?; fi
if [[ "$ACTION" == start ]] && process status >/dev/null; then echo '已运行，更新请使用 restart'; exit 0; fi
ENV_FILE="$ROOT/backend/.env.prod"
[[ -f "$ENV_FILE" ]] || { echo '请先填写 backend/.env.prod，参考 deploy/production.env.example'; exit 1; }
command -v "$PYTHON" >/dev/null
"$PYTHON" -c 'import sys; assert sys.version_info[:2] == (3, 12), "需要 Python 3.12；可设置 DEPLOY_PYTHON"'
# Configuration uses only the standard library: fail before builds and dependency downloads.
if ! env -i PATH="$PATH" APP_ENV_FILE="$ENV_FILE" APP_ENV=production AUTO_CREATE_SCHEMA=false INLINE_SCHEDULER_ENABLED=true PYTHONPATH="$ROOT/backend" "$PYTHON" - <<'PY'
from app.config import settings, validate_production_settings
try:
    validate_production_settings()
    placeholders = [name for name, value in {
        'DATABASE_URL': settings.database_url, 'JWT_SECRET': settings.jwt_secret,
        'PII_KEY': settings.pii_key_material, 'ADMIN_PASSWORD': settings.admin_password,
    }.items() if 'REPLACE_' in value]
    if placeholders:
        raise RuntimeError('请替换模板占位符：' + ', '.join(placeholders))
except RuntimeError as exc:
    print(str(exc))
    print('请修改 backend/.env.prod。JWT_SECRET 至少 32 字符，PII_KEY 至少 24 字符，且不能以 development- 开头。')
    print('JWT_SECRET 可使用 openssl rand -hex 32 生成；已有数据库的 PII_KEY 请勿随意更换。')
    raise SystemExit(1)
PY
then
 echo '生产配置检查失败；尚未构建、安装依赖、执行迁移或切换服务。' >&2
 exit 1
fi
command -v npm >/dev/null
command -v curl >/dev/null
mkdir -p "$ROOT/.runtime/releases" "$ROOT/logs"
exec > >(tee -a "$ROOT/logs/deploy-$(date +%Y%m%d-%H%M%S).log") 2>&1
chmod 600 "$ENV_FILE"
RELEASE="$(mktemp -d "$ROOT/.runtime/releases/release-XXXXXXXX")"
trap 'echo "部署失败（行 $LINENO）；查看 logs/deploy-*.log、logs/app.log 和 ./deploy.sh status。数据库不会自动回滚。" >&2' ERR
VITE_API_URL="https://$DOMAIN" npm ci --prefix "$ROOT/apps/admin"
VITE_API_URL="https://$DOMAIN" npm run build --prefix "$ROOT/apps/admin"
mkdir -p "$RELEASE/backend" "$RELEASE/admin"
cp -R "$ROOT/backend/app" "$ROOT/backend/alembic" "$RELEASE/backend/"
cp "$ROOT/backend/alembic.ini" "$RELEASE/backend/"
cp "$ROOT/deploy/serve.py" "$RELEASE/backend/"
cp -R "$ROOT/apps/admin/dist/." "$RELEASE/admin/"
"$PYTHON" -m venv "$RELEASE/venv"
"$RELEASE/venv/bin/pip" install -r "$ROOT/backend/requirements.txt"
# Isolate configuration from inherited shell variables and the development .env.
prod() {
 env -i PATH="$PATH" HOME="$ROOT/.runtime" APP_ENV_FILE="$ENV_FILE" APP_ENV=production AUTO_CREATE_SCHEMA=false INLINE_SCHEDULER_ENABLED=true PYTHONPATH="$RELEASE/backend" "$RELEASE/venv/bin/python" "$@"
}
prod -c 'from app.config import settings,validate_production_settings; from app.database import engine; from sqlalchemy import text; validate_production_settings(); assert not any("REPLACE_" in v for v in [settings.database_url,settings.jwt_secret,settings.pii_key_material,settings.admin_password]), "Replace production placeholders"; assert settings.database_url.startswith("mysql"), "Production requires MySQL"; c=engine.connect(); c.execute(text("SELECT 1")); c.close()'
if [[ "$ACTION" == check ]]; then echo '构建、配置与数据库连接检查通过；未执行迁移、未切换服务。'; exit 0; fi
# Never stop an unrelated process occupying our port.
if ! process status >/dev/null; then
 "$PYTHON" -c 'import socket,sys; s=socket.socket(); s.bind((sys.argv[1],int(sys.argv[2]))); s.close()' "$BIND_HOST" "$PORT"
fi
(cd "$RELEASE/backend" && prod -m alembic upgrade head)
OLD="$(readlink "$ROOT/.runtime/current" || true)"
launch() {
 local release="$1"
 env -i PATH="$PATH" HOME="$ROOT/.runtime" APP_ENV_FILE="$ENV_FILE" APP_ENV=production AUTO_CREATE_SCHEMA=false INLINE_SCHEDULER_ENABLED=true ADMIN_DIST="$release/admin" PYTHONUNBUFFERED=1 PYTHONPATH="$release/backend" \
 "$PYTHON" "$ROOT/deploy/process.py" start --state "$STATE" --release "$release" --log "$ROOT/logs/app.log" -- \
 "$release/venv/bin/python" -m uvicorn serve:app --host "$BIND_HOST" --port "$PORT" --workers 1 --no-proxy-headers
}
ready() {
 for attempt in {1..60}; do
  process status >/dev/null || return 1
  # Connection failures are expected while Uvicorn starts; report only final failure.
  if curl -fs --max-time 2 "http://$BIND_HOST:$PORT/health/ready" >/dev/null; then return 0; fi
  sleep 2
 done
 return 1
}
switch_release() {
 ln -sfn "$1" "$ROOT/.runtime/current.next"
 mv -Tf "$ROOT/.runtime/current.next" "$ROOT/.runtime/current"
}
process stop
if launch "$RELEASE" && ready; then
 switch_release "$RELEASE"
 echo "部署完成：https://$DOMAIN/（后台）；API /v1、/admin；日志 ./deploy.sh logs"
 exit 0
fi
echo '新版本启动失败，停止新进程并尝试恢复旧程序。'
process stop
if [[ -n "$OLD" && -d "$OLD" ]]; then
 if launch "$OLD" && ready; then
  echo '旧程序已恢复且健康检查通过；数据库迁移未回滚，请确认兼容性。'
 else
  echo '旧程序也未就绪，请查看 logs/app.log。'
 fi
fi
exit 1

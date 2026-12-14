"""Local operator recovery commands; never print or accept plaintext passwords in argv."""
import argparse
import getpass
from sqlalchemy import select
from .database import SessionLocal, engine
from .models import AdminUser, AuditLog
from .schema import verify_schema
from .security import hash_password


def reset_admin_password(db, username, password):
    if len(password) < 10 or len(password) > 128:
        raise ValueError('密码长度必须为 10–128 位')
    admin = db.scalar(select(AdminUser).where(AdminUser.username == username).with_for_update())
    if not admin:
        raise ValueError('管理员不存在，请检查用户名')
    admin.password_hash = hash_password(password)
    admin.session_version += 1
    db.add(AuditLog(actor_type='SYSTEM', action='ADMIN_PASSWORD_RESET', target_type='admin_user', target_id=str(admin.id), details={'username': username}))


def main():
    parser = argparse.ArgumentParser(description='会员积分系统运维工具')
    parser.add_argument('command', choices=['reset-admin-password'])
    parser.add_argument('--username', required=True)
    args = parser.parse_args()
    password = getpass.getpass('新密码（至少10位）：')
    if password != getpass.getpass('再次输入新密码：'):
        parser.error('两次密码不一致')
    verify_schema(engine)
    try:
        with SessionLocal.begin() as db:
            reset_admin_password(db, args.username, password)
    except ValueError as exc:
        parser.error(str(exc))
    print('管理员密码已重置，旧会话已失效。')


if __name__ == '__main__':
    main()

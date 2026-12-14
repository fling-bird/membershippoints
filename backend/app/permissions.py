ROLE_DEFINITIONS = {
    "SUPER_ADMIN": {
        "name": "超级管理员",
        "permissions": ["*"],
    },
    "OPERATOR": {
        "name": "内容运营",
        "permissions": ["dashboard:read", "customer:read", "customer:write", "account:read", "account:write", "announcement:write", "feedback:write", "machine:write", "task:read", "task:write", "adjustment:read"],
    },
    "RULE_ADMIN": {
        "name": "规则管理员",
        "permissions": ["dashboard:read", "rule:read", "rule:write", "release:write", "service:write", "account:read", "task:read"],
    },
    "FINANCE": {
        "name": "财务",
        "permissions": ["dashboard:read", "redemption:read", "redemption:write", "redemption:complete", "ledger:read", "account:read", "adjustment:read", "adjustment:write"],
    },
    "REDEMPTION_REVIEWER": {
        "name": "兑换审核员",
        "permissions": ["dashboard:read", "redemption:read", "redemption:write", "account:read"],
    },
    "REDEMPTION_DELIVERY": {
        "name": "兑换交付员",
        "permissions": ["dashboard:read", "redemption:read", "redemption:complete"],
    },
    "AUDITOR": {
        "name": "审计员",
        "permissions": ["dashboard:read", "customer:read", "pii:read", "account:read", "task:read", "ledger:read", "redemption:read", "audit:read", "rule:read", "adjustment:read"],
    },
}


def has_permission(permissions: list[str], required: str) -> bool:
    return "*" in permissions or required in permissions

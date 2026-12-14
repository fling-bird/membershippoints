"""Release artifacts: server-signed browser uploads and private downloads."""
import re
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse, unquote

import jwt
from fastapi import HTTPException
from .config import settings


def endpoint():
    raw = settings.oss_endpoint.rstrip('/')
    parsed = urlparse(raw if '://' in raw else 'https://' + raw)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.port:
        raise HTTPException(503, 'OSS Endpoint 配置无效，请使用 HTTPS 公网 Endpoint')
    return parsed.hostname


def region():
    if settings.oss_region:
        return settings.oss_region
    match = re.fullmatch(r'oss-([a-z0-9-]+)\.aliyuncs\.com', endpoint())
    return match.group(1) if match else ''


def configured():
    return bool(settings.oss_access_key_id and settings.oss_access_key_secret and settings.oss_endpoint and settings.oss_bucket)


def limits():
    return {'configured': configured(), 'max_bytes': min(max(settings.oss_max_upload_bytes, 1), 268435456),
            'extensions': ['.exe', '.msi', '.zip']}


def bucket():
    if not configured() or not region():
        raise HTTPException(503, 'OSS 尚未配置完整，请配置访问凭据、Bucket、Endpoint 和 Region')
    import oss2
    return oss2.Bucket(oss2.AuthV4(settings.oss_access_key_id, settings.oss_access_key_secret),
                       'https://' + endpoint(), settings.oss_bucket, region=region(), connect_timeout=10)


def prefix():
    value = settings.oss_key_prefix.strip('/') or 'membershippoints/client'
    if not re.fullmatch(r'[a-zA-Z0-9_/-]+', value):
        raise HTTPException(503, 'OSS 上传目录配置无效')
    return value + '/'


def base_url():
    base = settings.oss_public_base_url.rstrip('/') or f'https://{settings.oss_bucket}.{endpoint()}'
    parsed = urlparse(base)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise HTTPException(503, 'OSS 下载域名必须为 HTTPS 地址')
    return base


def object_key_from_url(url):
    if not configured():
        return None
    parsed = urlparse(url)
    if parsed.query or parsed.fragment:
        return None
    bases = [base_url(), f'https://{settings.oss_bucket}.{endpoint()}']
    for base in bases:
        if url.startswith(base + '/'):
            key = unquote(url[len(base)+1:])
            if key.startswith(prefix()) and '..' not in key.split('/'):
                return key
    return None


def issue_upload(actor_id, version, filename, size, sha256):
    if not configured():
        raise HTTPException(503, 'OSS 尚未配置，请先完成存储配置')
    suffix = '.' + filename.rsplit('.', 1)[-1].lower()
    if suffix not in limits()['extensions']:
        raise HTTPException(422, '仅支持 EXE、MSI 或 ZIP 安装包')
    if size <= 0 or size > limits()['max_bytes']:
        raise HTTPException(422, '安装包为空或超过上传大小限制')
    key = f'{prefix()}{version}/{uuid.uuid4().hex}{suffix}'
    url = f'{base_url()}/{key}'
    if len(url) > 500:
        raise HTTPException(503, 'OSS 下载地址过长，请缩短配置域名或目录')
    headers = {'Content-Type': 'application/zip' if suffix == '.zip' else 'application/octet-stream',
               'x-oss-forbid-overwrite': 'true', 'x-oss-meta-sha256': sha256.lower()}
    ttl = min(max(settings.oss_upload_ttl_seconds, 60), 3600)
    now = datetime.now(timezone.utc)
    try:
        upload_url = bucket().sign_url('PUT', key, ttl, headers=headers, slash_safe=True)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(502, '无法签发 OSS 上传地址，请检查存储配置')
    ticket = jwt.encode({'type': 'release_upload', 'sub': str(actor_id), 'version': version,
                         'key': key, 'size': size, 'sha256': sha256.lower(), 'url': url,
                         'iat': now, 'exp': now + timedelta(seconds=ttl)}, settings.jwt_secret, algorithm='HS256')
    return {'upload_url': upload_url, 'upload_headers': headers, 'download_url': url,
            'object_key': key, 'upload_token': ticket, 'expires_in': ttl}


def verify_upload(ticket, actor_id, version=None, url=None, sha256=None):
    try:
        claims = jwt.decode(ticket, settings.jwt_secret, algorithms=['HS256'], options={'require': ['exp', 'sub', 'type']})
        if claims['type'] != 'release_upload' or claims['sub'] != str(actor_id):
            raise ValueError()
        if version is not None and claims['version'] != version:
            raise ValueError()
        if url is not None and claims['url'] != url:
            raise ValueError()
        if sha256 is not None and claims['sha256'] != sha256.lower():
            raise ValueError()
        if object_key_from_url(claims['url']) != claims['key']:
            raise ValueError()
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(409, '上传凭据无效或已过期，请重新选择安装包上传')
    try:
        info = bucket().head_object(claims['key'])
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(409, '尚未确认安装包上传完成，请重试上传校验')
    if info.content_length != claims['size'] or info.headers.get('x-oss-meta-sha256') != claims['sha256']:
        raise HTTPException(409, 'OSS 安装包大小或校验信息不匹配，请重新上传')
    return {'download_url': claims['url'], 'sha256': claims['sha256'], 'size': claims['size']}


def validate_release_upload(body, actor_id, previous=None):
    if previous and body.download_url == previous.download_url and body.sha256.lower() == previous.sha256.lower():
        return
    if body.upload_token:
        verify_upload(body.upload_token, actor_id, body.version, body.download_url, body.sha256)
    elif object_key_from_url(body.download_url):
        raise HTTPException(422, '请通过安装包上传入口完成 OSS 上传后再保存')


def download_url(url):
    key = object_key_from_url(url)
    if not key:
        return url
    try:
        return bucket().sign_url('GET', key, min(max(settings.oss_download_ttl_seconds, 60), 3600), slash_safe=True)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(502, '暂时无法获取安装包下载地址，请稍后重试')

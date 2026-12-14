from dataclasses import replace
from types import SimpleNamespace
from urllib.parse import urlparse
import pytest
from fastapi import HTTPException
from app import oss_storage
from test_api import make_client
from test_pool import session_headers

class FakeBucket:
    def __init__(self): self.objects = {}; self.signed = []
    def sign_url(self, method, key, expires, **kwargs):
        self.signed.append((method, key, kwargs))
        return f'https://test.oss-cn-hangzhou.aliyuncs.com/{key}?signed={method}'
    def head_object(self, key):
        if key not in self.objects: raise RuntimeError('missing')
        return self.objects[key]

@pytest.fixture
def storage(monkeypatch):
    monkeypatch.setattr(oss_storage, 'settings', replace(oss_storage.settings, oss_access_key_id='test-id', oss_access_key_secret='test-secret', oss_endpoint='https://oss-cn-hangzhou.aliyuncs.com', oss_region='cn-hangzhou', oss_bucket='test', oss_key_prefix='membershippoints/client/', oss_public_base_url=''))
    bucket = FakeBucket()
    monkeypatch.setattr(oss_storage, 'bucket', lambda: bucket)
    return bucket

def test_upload_unique_keys_headers_and_ticket_binding(storage):
    first = oss_storage.issue_upload(1, '1.2.0', 'setup.msi', 20, 'a'*64)
    second = oss_storage.issue_upload(1, '1.2.0', 'setup.msi', 20, 'a'*64)
    assert first['object_key'] != second['object_key']
    assert first['upload_headers']['x-oss-forbid-overwrite'] == 'true'
    assert first['upload_headers']['x-oss-meta-sha256'] == 'a'*64
    with pytest.raises(HTTPException): oss_storage.verify_upload(first['upload_token'], 2)
    with pytest.raises(HTTPException): oss_storage.verify_upload(first['upload_token'], 1)
    storage.objects[first['object_key']] = SimpleNamespace(content_length=20, headers={'x-oss-meta-sha256': 'a'*64})
    assert oss_storage.verify_upload(first['upload_token'], 1)['size'] == 20
    with pytest.raises(HTTPException): oss_storage.verify_upload(first['upload_token'], 1, version='1.3.0')
    with pytest.raises(HTTPException): oss_storage.verify_upload(first['upload_token'], 1, sha256='b'*64)
    storage.objects[first['object_key']].content_length = 21
    with pytest.raises(HTTPException): oss_storage.verify_upload(first['upload_token'], 1)

def test_upload_validation_and_owned_download(storage):
    with pytest.raises(HTTPException): oss_storage.issue_upload(1, '1.0.0', 'x.html', 1, 'a'*64)
    with pytest.raises(HTTPException): oss_storage.issue_upload(1, '1.0.0', 'x.exe', 0, 'a'*64)
    with pytest.raises(HTTPException): oss_storage.issue_upload(1, '1.0.0', 'x.exe', 268435457, 'a'*64)
    url = 'https://test.oss-cn-hangzhou.aliyuncs.com/membershippoints/client/1/x.exe'
    assert oss_storage.download_url(url).endswith('?signed=GET')
    assert oss_storage.object_key_from_url('https://test.oss-cn-hangzhou.aliyuncs.com.evil.example/membershippoints/client/x.exe') is None
    assert oss_storage.object_key_from_url(url.replace('/1/x.exe', '/%2E%2E/x.exe')) is None
    assert oss_storage.download_url('https://cdn.example.org/legacy.exe') == 'https://cdn.example.org/legacy.exe'

def test_release_upload_and_private_download_flow(storage):
    client = make_client(); admin, members = session_headers(client)
    payload = {'version': '1.4.0', 'filename': 'setup.exe', 'size': 10, 'sha256': 'a'*64}
    assert client.post('/admin/services/releases/presign', headers=members[0], json=payload).status_code == 403
    signed = client.post('/admin/services/releases/presign', headers=admin, json=payload)
    assert signed.status_code == 200
    signed = signed.json()
    body = {'version': '1.4.0', 'channel': 'STABLE', 'status': 'PUBLISHED', 'download_url': signed['download_url'], 'sha256': 'a'*64, 'notes': '发布说明', 'upload_token': signed['upload_token']}
    headers = {**admin, 'Idempotency-Key': 'release-upload-flow'}
    assert client.post('/admin/services/releases/verify-upload', headers=admin, json={'upload_token': signed['upload_token']}).status_code == 409
    storage.objects[signed['object_key']] = SimpleNamespace(content_length=10, headers={'x-oss-meta-sha256': 'a'*64})
    assert client.post('/admin/services/releases/verify-upload', headers=admin, json={'upload_token': signed['upload_token']}).status_code == 200
    created = client.post('/admin/services/releases', headers=headers, json=body)
    assert created.status_code == 200
    release = created.json()
    assert client.post('/admin/services/releases', headers=headers, json=body).json() == release
    assert 'upload_token' not in release
    assert client.post('/admin/services/releases/presign', headers=admin, json=payload).status_code == 409
    assert client.get('/admin/services/releases', headers=admin).json()['items'][0]['artifact_locked']
    member_release = client.get('/v1/services/release', headers=members[0]).json()
    result = client.get(member_release['download_endpoint'], headers=members[0])
    assert result.status_code == 200 and result.json()['url'].endswith('?signed=GET')
    assert client.get(member_release['download_endpoint']).status_code in (401, 403)
    update = {**release, 'status': 'OFFLINE'}
    assert client.put(f"/admin/services/releases/{release['id']}", headers={**admin, 'Idempotency-Key':'offline-upload-flow'}, json=update).status_code == 200
    assert client.get(member_release['download_endpoint'], headers=members[0]).status_code == 404

def test_sdk_v4_signing_without_network(monkeypatch):
    monkeypatch.setattr(oss_storage, 'settings', replace(oss_storage.settings, oss_access_key_id='test-id', oss_access_key_secret='test-secret', oss_endpoint='oss-cn-hangzhou.aliyuncs.com', oss_region='', oss_bucket='test', oss_public_base_url=''))
    result = oss_storage.issue_upload(1, '1.0.0', 'client.zip', 10, 'b'*64)
    assert 'OSS4-HMAC-SHA256' in result['upload_url']
    assert urlparse(result['upload_url']).scheme == 'https'

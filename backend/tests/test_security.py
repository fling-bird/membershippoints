from app.security import (
    create_token,
    decode_token,
    decrypt_pii,
    encrypt_pii,
    hash_password,
    mask_id_number,
    mask_phone,
    verify_password,
)
from app.permissions import has_permission


def test_password_hash_and_tokens():
    encoded = hash_password("correct horse battery staple")
    assert verify_password("correct horse battery staple", encoded)
    assert not verify_password("wrong", encoded)
    token = create_token("client:1", "access", {"kind": "client", "sv": 2})
    assert decode_token(token)["sv"] == 2


def test_pii_is_encrypted_and_masked():
    phone = "13800138000"
    cipher = encrypt_pii(phone)
    assert phone not in cipher
    assert decrypt_pii(cipher) == phone
    assert mask_phone(phone) == "138****8000"
    assert mask_id_number("110101199001011234") == "110***********1234"


def test_permission_matching_is_explicit():
    assert has_permission(["*"], "admin:write")
    assert has_permission(["customer:read"], "customer:read")
    assert not has_permission(["customer:read"], "customer:write")

import pytest

from app import crypto


def test_encrypt_decrypt_roundtrip():
    key = crypto.generate_key()
    cipher = crypto.make_cipher(key)
    token = crypto.encrypt(cipher, "super-secret-api-key")
    assert token != b"super-secret-api-key"
    assert crypto.decrypt(cipher, token) == "super-secret-api-key"


def test_decrypt_with_wrong_key_fails():
    cipher1 = crypto.make_cipher(crypto.generate_key())
    cipher2 = crypto.make_cipher(crypto.generate_key())
    token = crypto.encrypt(cipher1, "hello")
    with pytest.raises(Exception):
        crypto.decrypt(cipher2, token)


def test_password_hash_and_verify():
    hashed = crypto.hash_password("hunter2")
    assert hashed != "hunter2"
    assert crypto.verify_password("hunter2", hashed) is True
    assert crypto.verify_password("wrong", hashed) is False


def test_password_hash_is_salted():
    a = crypto.hash_password("same")
    b = crypto.hash_password("same")
    assert a != b
    assert crypto.verify_password("same", a)
    assert crypto.verify_password("same", b)

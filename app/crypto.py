"""Encryption at rest (Fernet) and password hashing (bcrypt)."""
import bcrypt
from cryptography.fernet import Fernet


def generate_key() -> str:
    """Generate a new urlsafe Fernet key (store in PORTAL_ENCRYPTION_KEY)."""
    return Fernet.generate_key().decode()


def make_cipher(key: str) -> Fernet:
    """Build a Fernet cipher from a urlsafe base64 key string."""
    return Fernet(key.encode() if isinstance(key, str) else key)


def encrypt(cipher: Fernet, plaintext: str) -> bytes:
    return cipher.encrypt(plaintext.encode())


def decrypt(cipher: Fernet, token: bytes) -> str:
    if isinstance(token, str):
        token = token.encode()
    return cipher.decrypt(token).decode()


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


def verify_password(pw: str, hashed: str) -> bool:
    if not hashed:
        return False
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except (ValueError, TypeError):
        return False

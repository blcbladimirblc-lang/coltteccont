"""Contraseñas con hash PBKDF2 (el Excel original las guardaba en texto plano)."""
import hashlib
import hmac
import os

ITERACIONES = 200_000


def hash_password(password: str, salt: bytes | None = None) -> tuple[str, str]:
    salt = salt or os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERACIONES)
    return dk.hex(), salt.hex()


def verificar_password(password: str, hash_hex: str, salt_hex: str) -> bool:
    calc, _ = hash_password(password, bytes.fromhex(salt_hex))
    return hmac.compare_digest(calc, hash_hex)

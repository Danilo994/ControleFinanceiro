"""Login com senha guardada como hash bcrypt."""
from __future__ import annotations

import hashlib
import hmac
import time

import bcrypt
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import User

MIN_PASSWORD_LEN = 8
MAX_PASSWORD_BYTES = 72  # limite do bcrypt


def hash_password(password: str) -> str:
    _validate_password(password)
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), password_hash.encode())
    except ValueError:
        return False


def _validate_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LEN:
        raise ValueError(f"A senha precisa ter pelo menos {MIN_PASSWORD_LEN} caracteres.")
    if len(password.encode()) > MAX_PASSWORD_BYTES:
        raise ValueError("A senha é longa demais (máx. 72 bytes).")


def authenticate(session: Session, username: str, password: str) -> User | None:
    user = session.scalar(select(User).where(User.username == username.strip()))
    if user and verify_password(password, user.password_hash):
        return user
    return None


def has_users(session: Session) -> bool:
    return (session.scalar(select(func.count(User.id))) or 0) > 0


def create_user(session: Session, username: str, password: str) -> User:
    username = username.strip()
    if not username:
        raise ValueError("Informe o usuário.")
    user = User(username=username, password_hash=hash_password(password))
    session.add(user)
    session.flush()
    return user


def _signature(secret: str, user: User, expires: int) -> str:
    # inclui o hash da senha: trocar a senha invalida os tokens antigos
    msg = f"{user.id}.{expires}.{user.password_hash}".encode()
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


def make_token(user: User, secret: str, days: int = 30) -> str:
    """Token para o cookie de 'manter conectado': id.expiração.assinatura."""
    expires = int(time.time()) + days * 86400
    return f"{user.id}.{expires}.{_signature(secret, user, expires)}"


def user_from_token(session: Session, token: str | None, secret: str) -> User | None:
    try:
        user_id, expires, sig = (token or "").split(".")
        user_id, expires = int(user_id), int(expires)
    except ValueError:
        return None
    if expires < time.time():
        return None
    user = session.get(User, user_id)
    if user is None or not hmac.compare_digest(sig, _signature(secret, user, expires)):
        return None
    return user


def change_password(session: Session, user_id: int, current: str, new: str) -> None:
    user = session.get(User, user_id)
    if user is None or not verify_password(current, user.password_hash):
        raise ValueError("Senha atual incorreta.")
    user.password_hash = hash_password(new)

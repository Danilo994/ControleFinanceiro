import pytest

from app import auth
from app.seed import seed


def test_seed_and_login(session):
    seed(session, "admin", "senha-forte-1")
    seed(session, "admin", "senha-forte-1")  # idempotente
    assert auth.authenticate(session, "admin", "senha-forte-1") is not None
    assert auth.authenticate(session, "admin", "errada") is None
    assert auth.authenticate(session, "outro", "senha-forte-1") is None


def test_change_password(session):
    user = auth.create_user(session, "eu", "senha-antiga")
    with pytest.raises(ValueError):
        auth.change_password(session, user.id, "incorreta", "nova-senha-123")
    with pytest.raises(ValueError):
        auth.change_password(session, user.id, "senha-antiga", "curta")
    auth.change_password(session, user.id, "senha-antiga", "nova-senha-123")
    assert auth.authenticate(session, "eu", "nova-senha-123") is not None


def test_remember_token(session):
    user = auth.create_user(session, "tok", "senha-forte-1")
    token = auth.make_token(user, "segredo")
    assert auth.user_from_token(session, token, "segredo").id == user.id
    assert auth.user_from_token(session, token, "outro-segredo") is None
    assert auth.user_from_token(session, token.replace(".", ".9", 1), "segredo") is None
    assert auth.user_from_token(session, "lixo", "segredo") is None
    assert auth.user_from_token(session, None, "segredo") is None
    # trocar a senha invalida tokens antigos
    auth.change_password(session, user.id, "senha-forte-1", "senha-forte-2")
    assert auth.user_from_token(session, token, "segredo") is None

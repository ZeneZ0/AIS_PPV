import hashlib
import hmac
import os
import secrets
import threading
import time
from collections import defaultdict

from fastapi import APIRouter, Depends
from fastapi import HTTPException as H
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from .seed import DEMO
from .store import account, audit, connect, password

router = APIRouter(prefix="/api", tags=["Доступ"])


class Login(BaseModel):
    login: str = Field(pattern=r"^[A-Za-z0-9._-]{3,48}$")
    password: str = Field(default="", max_length=128)


bearer = HTTPBearer(auto_error=False)


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def user(auth: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if auth:
        with connect() as c:
            r = c.execute(
                "select a.login,a.role,s.token from account a join session s on s.login=a.login where s.token=%s and s.expires>now() and a.active",
                (hash_token(auth.credentials),),
            ).fetchone()
            if r:
                return r
    raise H(401, "Войдите в систему")


def roles(*allowed):
    def check(u=Depends(user)):
        if u["role"] not in allowed:
            raise H(403, "Недостаточно прав")
        return u

    return Depends(check)


admin = roles("admin")
dispatch = roles("dispatcher")
control = roles("dispatcher", "admin")
driver = roles("dispatcher", "driver")
book = roles("passenger", "dispatcher")
attempts = defaultdict(list)
lock = threading.Lock()


@router.get("/public")
def public():
    with connect() as c:
        return dict(
            demo=DEMO,
            city=c.execute(
                "select t.name from settings s join territory t on t.id=s.network"
            ).fetchone()["name"],
        )


@router.post("/register", status_code=201)
def register(x: Login):
    if len(x.password) < 10:
        raise H(422, "Минимум 10 символов")
    with connect() as c:
        account(c, x.login, "passenger", x.password)
        audit(c, x.login, "Регистрация")
    return {"ok": True}


@router.post("/login")
def login(x: Login):
    now = time.monotonic()
    with lock:
        recent = [t for t in attempts[x.login] if t > now - 60]
        if len(recent) >= 8:
            raise H(429, "Повторите через минуту")
        attempts[x.login] = recent + [now]
    with connect() as c:
        r = c.execute(
            "select * from account where login=%s and active", (x.login,)
        ).fetchone()
        demo = (
            DEMO
            and x.login
            in (
                "admin",
                "dispatcher",
                "driver",
                "driver2",
                "driver3",
                "driver4",
                "passenger",
                "passenger2",
            )
            and not x.password
        )
        if not r or not hmac.compare_digest(
            password(os.getenv("DEMO_PASSWORD", "") if demo else x.password, r["salt"]),
            r["hash"],
        ):
            raise H(401, "Неверный логин или пароль")
        token = secrets.token_urlsafe(32)
        c.execute("delete from session where expires<=now()")
        c.execute(
            "insert into session values(%s,%s,now()+interval '8 hours')",
            (hash_token(token), x.login),
        )
        audit(c, x.login, "Вход")
        with lock:
            attempts.pop(x.login, None)
        return dict(login=x.login, role=r["role"], token=token)


@router.post("/logout")
def logout(u=Depends(user)):
    with connect() as c:
        c.execute("delete from session where token=%s", (u["token"],))
        audit(c, u["login"], "Выход")
    return {"ok": True}

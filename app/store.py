import hashlib
import json
import os
import secrets

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb as J

from .geo import network, read, verify


def connect():
    return psycopg.connect(
        os.environ["DATABASE_URL"], row_factory=dict_row, connect_timeout=4
    )


def password(p, salt):
    return hashlib.pbkdf2_hmac("sha256", p.encode(), bytes.fromhex(salt), 600000).hex()


def account(c, login, role, pwd):
    salt = secrets.token_hex(16)
    c.execute(
        "insert into account(login,role,salt,hash) values(%s,%s,%s,%s)",
        (login, role, salt, password(pwd, salt)),
    )


def audit(c, actor, action, obj="", result="OK"):
    c.execute(
        "insert into audit(actor,action,object_id,result) values (%s,%s,%s,%s)",
        (actor, action, str(obj), str(result)),
    )


def import_geo(c, key):
    checksum = verify(key)
    folder = network(key)
    cfg = read(folder / "config.json")
    c.execute(
        "insert into territory values(%s,%s,%s) on conflict do nothing",
        (key, cfg["name"], cfg["timezone"]),
    )
    c.execute(
        "insert into network_version values(%s,%s,%s,%s) on conflict do nothing",
        (key, key, checksum, cfg["source"]),
    )
    if (
        c.execute("select hash from network_version where id=%s", (key,)).fetchone()[
            "hash"
        ]
        != checksum
    ):
        raise ValueError("Используйте новый идентификатор версии")
    for i, s in read(folder / "stops.json").items():
        c.execute(
            "insert into stop(id,osm,network_id,name,geom,verified) values(%s,%s,%s,%s,ST_SetSRID(ST_Point(%s,%s),4326),true) on conflict do nothing",
            (key + ":" + i, i, key, s["name"], *s["point"]),
        )


def legacy(path):
    import shutil
    import sqlite3
    from pathlib import Path

    from .geo import digest

    src = Path(path).resolve()
    copy = src.with_name(src.name + "." + digest(src)[:12] + ".bak")
    if not copy.exists():
        shutil.copy2(src, copy)
    if digest(copy) != digest(src):
        raise ValueError("Копия не совпадает. Остановите MVP.")
    db = sqlite3.connect(copy.as_uri() + "?mode=ro", uri=True)
    if db.execute("pragma integrity_check").fetchone()[0] != "ok":
        raise ValueError("Повреждённая SQLite")
    with connect() as c:
        c.execute(
            "insert into legacy_archive(sha,payload) values(%s,%s) on conflict do nothing",
            (
                digest(copy),
                J(
                    json.loads(
                        db.execute("select payload from state where id=1").fetchone()[0]
                    )
                ),
            ),
        )
        audit(c, "migration", "Архив MVP", digest(copy))
    db.close()

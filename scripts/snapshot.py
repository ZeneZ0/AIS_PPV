"""Consistent offline archive. Restore always creates a NEW database."""

import argparse
import hashlib
import json
import re
import subprocess
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]


def sha(b):
    return hashlib.sha256(b).hexdigest()


def manage(cmd, path, db="ppv", container=None, target=None):
    prefix = (
        ["docker", "exec", "-i", container]
        if container
        else ["docker", "compose", "exec", "-T", "db"]
    )

    def call(*args, body=None):
        return subprocess.run(
            prefix + list(args), input=body, stdout=subprocess.PIPE, check=True
        ).stdout

    def sql(name, q):
        return (
            call(
                "psql", "-U", "ppv", "-d", name, "-v", "ON_ERROR_STOP=1", "-At", "-c", q
            )
            .decode()
            .strip()
        )

    def counts(name):
        tables = [
            "account",
            "vehicle",
            "request",
            "trip_event",
            "audit",
            "experiment",
            "attempt",
            "metric",
            "stop",
            "plan",
            "route_event",
            "artifact",
        ]
        return sql(
            name,
            "select " + ",".join("(select count(*) from " + k + ")" for k in tables),
        )

    if cmd == "backup":
        if (
            sql(
                db,
                "select count(*) from experiment where state in ('running','cancel')",
            )
            != "0"
        ):
            raise RuntimeError("Завершите или отмените расчёты перед копированием")
        with zipfile.ZipFile(path, "x", zipfile.ZIP_DEFLATED) as z:
            hashes = {}

            def save(k, b):
                z.writestr(k, b)
                hashes[k] = sha(b)

            save("db.dump", call("pg_dump", "-U", "ppv", "-Fc", "-d", db))
            save("counts.txt", counts(db).encode())
            for root in ("data/experiments", "networks"):
                for f in (BASE / root).rglob("*"):
                    if f.is_file() and ".osrm" not in f.name:
                        save(f.relative_to(BASE).as_posix(), f.read_bytes())
            z.writestr("checksums.json", json.dumps(hashes))
        print("Backup verified by SHA-256 on restore:", path)
        return
    if not target or not re.fullmatch("ppv_[a-z0-9_]{2,36}", target):
        raise ValueError("Укажите новую БД ppv_...")
    dest = BASE / "data" / "restored" / target
    with zipfile.ZipFile(path) as z:
        sums = json.loads(z.read("checksums.json"))
        for k, h in sums.items():
            if sha(z.read(k)) != h:
                raise ValueError("Контрольная сумма: " + k)
            if not (dest / k).resolve().is_relative_to(dest.resolve()):
                raise ValueError("Недопустимый путь")
        dest.mkdir(exist_ok=False, parents=True)
        call("createdb", "-U", "ppv", target)
        call(
            "pg_restore",
            "-U",
            "ppv",
            "--exit-on-error",
            "--single-transaction",
            "--no-owner",
            "-d",
            target,
            body=z.read("db.dump"),
        )
        sql(target, "delete from session")
        if counts(target) != z.read("counts.txt").decode():
            raise ValueError("Не совпадает число строк")
        for k in sums:
            if k.startswith(("networks/", "data/experiments/")):
                z.extract(k, dest)
                if sha((dest / k).read_bytes()) != sums[k]:
                    raise ValueError("Ошибка извлечения")
        print("OK:", target, counts(target), len(sums), "checksums verified")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["backup", "restore"])
    p.add_argument("path", type=Path)
    p.add_argument("--db", default="ppv")
    p.add_argument("--container")
    p.add_argument("--target")
    manage(**vars(p.parse_args()))

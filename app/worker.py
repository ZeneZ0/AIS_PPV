"""One independent TraCI session per worker process."""

import csv
import time
import traceback

from . import geo, sumo
from .metrics import UNITS
from .store import connect

ROOT = geo.ROOT / "data" / "experiments"


def once():
    # One service per database. PostgreSQL releases this session lock on crash.
    with connect() as guard:
        guard.autocommit = True
        if not guard.execute(
            "select pg_try_advisory_lock(171449,3) as acquired"
        ).fetchone()["acquired"]:
            return False
        with guard.transaction():
            reason = "Исполнитель прерван. Повторите серию."
            guard.execute(
                "update attempt set state='error',error=%s where state='running'",
                (reason,),
            )
            guard.execute("update run set state='error' where state='running'")
            guard.execute(
                "update experiment set state='error',error=%s where state='running'",
                (reason,),
            )
            guard.execute(
                "update experiment set state='cancelled' where state='cancel'"
            )
        return process()


def process():
    with connect() as c:
        exp = c.execute(
            "select * from experiment where state='queued' order by id limit 1 for update skip locked"
        ).fetchone()
        if not exp:
            return False
        eid = exp["id"]
        c.execute("update experiment set state='running' where id=%s", (eid,))
        jobs = c.execute(
            "select r.*,s.parameters from run r join scenario s on s.id=r.scenario_id where s.experiment_id=%s order by r.seed,s.id",
            (eid,),
        ).fetchall()

    def cancelled():
        with connect() as c:
            return c.execute(
                "select state from experiment where id=%s", (eid,)
            ).fetchone()["state"] in ("cancel", "cancelled")

    for job in jobs:
        rid = job["id"]
        with connect() as c:
            n = c.execute(
                "select count(*)+1 n from attempt where run_id=%s", (rid,)
            ).fetchone()["n"]
            aid = c.execute(
                "insert into attempt(run_id,number,state,version) values (%s,%s,'running','darp-3') returning id",
                (rid, n),
            ).fetchone()["id"]
            c.execute("update run set state='running' where id=%s", (rid,))
        out = ROOT / str(eid) / str(rid) / str(aid)
        try:
            out.mkdir(parents=True, exist_ok=True)
            if cancelled():
                raise sumo.Cancelled()
            geo.write(ROOT / str(eid) / "manifest.json", exp["params"])
            result = sumo.run(job["parameters"], job["seed"], out, cancelled)
            if cancelled():
                raise sumo.Cancelled()
            with (out / "metrics.csv").open("w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f, delimiter=";")
                w.writerow(["Код", "Значение", "Единица", "Зерно", "Горизонт, мин"])
                for k, v in result.items():
                    w.writerow(
                        [k, v, UNITS[k], job["seed"], job["parameters"]["minutes"]]
                    )
            state = "done"
            error = None
        except sumo.Cancelled:
            state = "cancelled"
            error = "Остановлено диспетчером"
        except Exception as exc:
            state = "error"
            error = str(exc)[:400]
            traceback.print_exc()
            if out.exists():
                (out / "error.log").write_text(traceback.format_exc(), encoding="utf8")
        with connect() as c:
            if state == "done":
                for k, v in result.items():
                    c.execute(
                        "insert into metric values(%s,%s,%s,%s)", (aid, k, v, UNITS[k])
                    )
            for file in out.glob("*"):
                if file.is_file():
                    c.execute(
                        "insert into artifact values(%s,%s,%s)",
                        (aid, str(file.relative_to(ROOT)), geo.digest(file)),
                    )
            c.execute(
                "update attempt set state=%s,error=%s where id=%s", (state, error, aid)
            )
            c.execute("update run set state=%s where id=%s", (state, rid))
            if state != "done":
                c.execute(
                    "update experiment set state=%s,error=%s where id=%s",
                    (state, error, eid),
                )
        if state != "done":
            return True
    with connect() as c:
        c.execute(
            "update experiment set state=case when state='cancel' then 'cancelled' else 'done' end where id=%s",
            (eid,),
        )
    return True


if __name__ == "__main__":
    while True:
        try:
            if not once():
                time.sleep(1)
        except Exception:
            traceback.print_exc()
            time.sleep(4)

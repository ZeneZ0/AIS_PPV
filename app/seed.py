import os

from .economy import DEFAULT
from .geo import network, read
from .store import J, account, connect, import_geo

DEMO = os.environ.get("PPV_DEMO") == "1"


def seed():
    with connect() as c:
        if c.execute("select 1 from settings").fetchone():
            return
        key = os.getenv("PPV_NETWORK", "baley")
        import_geo(c, key)
        c.execute(
            "insert into settings(id,network,params) values(1,%s,%s)", (key, J(DEFAULT))
        )
        pwd = os.environ["DEMO_PASSWORD" if DEMO else "ADMIN_PASSWORD"]
        if len(pwd) < 10:
            raise ValueError("Требуется пароль от 10 символов")
        account(c, "admin", "admin", pwd)
        if not DEMO:
            return
        for name in [
            "passenger",
            "passenger2",
            "dispatcher",
            "driver",
            "driver2",
            "driver3",
            "driver4",
        ]:
            account(c, name, name.rstrip("234"), pwd)
        stops = list(read(network(key) / "stops.json"))
        for i, (name, kind, n, km, hour, fee, ownership, pos) in enumerate(
            [
                ("Лада Ларгус", "Легковой", 4, 15, 250, 45, "Собственный", 0),
                ("ГАЗель City", "Микроавтобус", 16, 31, 420, 120, "Муниципальный", 1),
                ("Ford Galaxy", "Минивэн", 6, 18, 300, 75, "Привлечённый", 4),
                ("ПАЗ Вектор", "Автобус", 30, 46, 560, 180, "Корпоративный", 2),
            ],
            1,
        ):
            ca = c.execute(
                "insert into carrier(name,ownership) values(%s,%s) returning id",
                ("Парк " + str(i), ownership),
            ).fetchone()["id"]
            vid = c.execute(
                "insert into vehicle(name,kind,capacity,km,hour,fee,carrier_id,pos,available) values(%s,%s,%s,%s,%s,%s,%s,%s,true) returning id",
                (name, kind, n, km, hour, fee, ca, key + ":" + stops[pos % len(stops)]),
            ).fetchone()["id"]
            c.execute(
                "insert into shift(vehicle_id,driver,starts,ends) values(%s,%s,now(),now()+interval '12 hours')",
                (vid, "driver" + (str(i) if i > 1 else "")),
            )


if __name__ == "__main__":
    seed()

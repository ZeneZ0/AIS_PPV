import { useState, useRef } from "react";
import {
  ArrowDownUp,
  Route,
  Users,
  BusFront,
  Plus,
  RefreshCw,
  Clock3,
  MapPin,
  Locate,
  CheckCircle2,
  Search,
  Waypoints,
} from "lucide-react";
import {
  Data,
  Obj,
  Props,
  api,
  active,
  form,
  fmt,
  stop,
  vehicle,
  Box,
  Badge,
  RideName,
  num,
  options,
  places,
  Table,
  statuses,
} from "./lib";
import { MapView } from "./Map";
function Booking({ s, act, done }: Props & { done: () => void }) {
  const [a, A] = useState(""),
    [b, B] = useState(""),
    [field, F] = useState(0),
    [kind, K] = useState("now");
  const key = useRef(crypto.randomUUID());
  if (!s.stops || Object.keys(s.stops).length < 2)
    return (
      <p role="alert">Недостаточно остановок. Обратитесь к администратору.</p>
    );
  const passengers = (s.users ?? []).filter(
    (u) => u.active && u.role === "passenger",
  );
  const missing = s.role === "dispatcher" && passengers.length === 0;

  const pick = (k: string) => {
    if (!field) {
      A(k);
      F(1);
    } else {
      B(k);
      F(0);
    }
  };
  return (
    <div className="split">
      <form
        className="panel stack"
        onSubmit={async (e) => {
          let x = form(e);
          if (x.ready) x.ready = new Date(x.ready).toISOString();
          if (await act("requests", { ...x, _key: key.current })) {
            key.current = crypto.randomUUID();
            done();
          }
        }}
      >
        <h2>Параметры поездки</h2>
        {s.role === "dispatcher" && (
          <label>
            Пассажир
            <select name="owner" required disabled={missing}>
              {missing && <option value="">Нет активных пассажиров</option>}
              {passengers.map((u) => (
                <option key={u.login}>{u.login}</option>
              ))}
            </select>
          </label>
        )}
        <div className="stack stops">
          <label>
            Откуда
            <select
              name="origin"
              onFocus={() => F(0)}
              value={a}
              onChange={(e) => {
                A(e.target.value);
                F(1);
              }}
              required
            >
              <option value="">Выберите остановку</option>
              {places(s)}
            </select>
          </label>
          <button
            type="button"
            className="icon swap"
            title="Поменять местами"
            onClick={() => {
              A(b);
              B(a);
            }}
          >
            <ArrowDownUp />
          </button>
          <label>
            Куда
            <select
              name="destination"
              value={b}
              onFocus={() => F(1)}
              onChange={(e) => B(e.target.value)}
              required
            >
              <option value="">Выберите остановку</option>
              {places(s)}
            </select>
          </label>
        </div>
        {a && a === b && <small>Выберите разные остановки</small>}
        <div className="two">
          <label>
            Когда
            <select
              name="kind"
              value={kind}
              onChange={(e) => K(e.target.value)}
            >
              {options({
                now: "Сейчас",
                later: "Ко времени",
                regular: "Регулярно",
              })}
            </select>
          </label>
          <label>
            Пассажиры
            <input
              name="seats"
              type="number"
              defaultValue={1}
              required
              min={1}
              max={90}
            />
          </label>
        </div>
        {kind !== "now" && (
          <label>
            Время подачи на устройстве
            <input required name="ready" type="datetime-local" />
          </label>
        )}
        {kind === "regular" && (
          <div className="two">
            <label>
              Поездок
              <input
                name="count"
                type="number"
                min={2}
                max={30}
                defaultValue={3}
              />
            </label>
            <label>
              Интервал, дней
              <input
                name="interval"
                type="number"
                min={1}
                max={7}
                defaultValue={1}
              />
            </label>
          </div>
        )}
        <button
          className="primary"
          disabled={
            missing ||
            !a ||
            !b ||
            a === b ||
            !s.stops[a]?.active ||
            !s.stops[b]?.active
          }
        >
          <Plus />
          Создать заявку
        </button>
      </form>
      <div className="panel stack">
        <div className="row">
          <h2>Выбор на карте</h2>
          <span className="muted">{field ? "Куда" : "Откуда"}</span>
        </div>
        <MapView s={s} onPick={pick} pair={[a, b]} />
        <small>
          Нажмите на две остановки. Варианты для сравнения. Рекомендация
          минимизирует расчётные расходы без активации. Назначение выполняется
          автоматически.
        </small>
      </div>
    </div>
  );
}
function Explain({ s, data }: { s: Data; data: Obj }) {
  let d = data.decision;
  return (
    <div className="stack">
      {d ? (
        <>
          <h3>{d.vehicle ? vehicle(s, d.vehicle) : "Назначения нет"}</h3>
          <div>
            {d.reason} · {num(d.ms)} мс
          </div>
          <small>
            F = w₁U/Uref + w₂C/Cref + w₃W/Wref + w₄D/Dref + w₅(1 − η)
          </small>
          {d.weights && (
            <small>
              Веса {d.weights.join(" / ")} · Масштабы {d.refs.join(" / ")}
            </small>
          )}
          <Table
            cols={[
              "Транспорт",
              "Места в плане",
              "F",
              "Расходы, ₽",
              "Ожид., с",
              "Объезд, с",
              "η, %",
              "В салоне",
              "Решение",
            ]}
            rows={d.options.map((o: Obj) => [
              (o.chosen ? "✓ " : "") + vehicle(s, o.vehicle),
              o.i ? o.i + " / " + o.j : "—",
              num(o.F, 6),
              num(o.C),
              num(o.wait),
              num(o.extra),
              o.eta != null ? num(100 * o.eta) : "—",
              o.load ?? "—",
              o.reason || (o.chosen ? "Выбран" : "Допустим"),
            ])}
          />
          <small>
            Позиции посадки и высадки указаны после вставки. F, расходы и
            загрузка вычислены для всего плана.
          </small>
        </>
      ) : (
        <p>Расчёт ещё не запускался.</p>
      )}
      <h3>События заявки</h3>
      {data.history.map((x: Obj, i: number) => (
        <div className="row" key={i}>
          <span>
            {statuses[x.kind] || x.kind}{" "}
            {x.vehicle_id ? " · ТС " + x.vehicle_id : ""}
          </span>
          <small>{fmt(x.time, true)}</small>
        </div>
      ))}
    </div>
  );
}
export function Operations({
  s,
  act,
  page,
  go,
}: { page: string; go: (p: string) => void } & Props) {
  const [filter, set] = useState(""),
    [query, Q] = useState(""),
    [dlg, D] = useState<Obj | null>(null),
    [focus, select] = useState(0),
    [asc, sort] = useState(false);
  const op = s.role === "dispatcher",
    home = page === "home",
    all = s.requests.filter(active),
    available = s.vehicles.filter(
      (v) => v.available && v.driver && v.end > Date.now() / 1000,
    );
  const rows = (home ? all : s.requests).filter(
    (r) =>
      (!filter || filter === r.status) &&
      [r.id, r.owner, stop(s, r.origin), stop(s, r.destination)]
        .join(" ")
        .toLowerCase()
        .includes(query.toLowerCase()),
  );
  if (asc) rows.reverse();
  if (page === "new")
    return <Booking s={s} act={act} done={() => go(op ? "home" : "rides")} />;
  const rides = (
    <div className="stack rideList">
      {rows.map((r) => (
        <article className="ride stack" key={r.id}>
          <div className="row">
            <small>
              № {r.id} · {fmt(r.ready_at, true)} {r.series ? " · Серия" : ""}
            </small>
            <Badge value={r.status} />
          </div>
          <RideName s={s} r={r} />
          <div className="inline muted">
            <Users />
            {r.seats}
            {op && " · " + r.owner}
            {r.vehicle && (
              <>
                <BusFront />
                {vehicle(s, r.vehicle)}
              </>
            )}
          </div>
          {r.eta && (
            <small>
              Подача к {fmt(r.eta)} · Прибытие к {fmt(r.arrival)}
            </small>
          )}
          {r.status === "onboard" && <small>Прибытие к {fmt(r.arrival)}</small>}
          {r.reason && <small className="note">{r.reason}</small>}
          {r.confirmed && active(r) && (
            <span className="inline good">
              <CheckCircle2 />
              Подтверждена
            </span>
          )}
          {!op && active(r) && r.vehicle && (
            <MapView s={s} pair={[r.origin, r.destination]} />
          )}
          <div className="inline buttons">
            {op && (
              <button
                onClick={async () => {
                  const data = await act(
                    "requests/" + r.id + "/decision",
                    undefined,
                    "GET",
                  );
                  if (data) D({ r, data });
                }}
              >
                <Waypoints />
                Расчёт
              </button>
            )}
            {op && active(r) && r.status !== "onboard" && (
              <button onClick={() => D({ r })}>Назначить</button>
            )}
            {r.status === "assigned" && !r.confirmed && (
              <button onClick={() => act("requests/" + r.id + "/confirm", {})}>
                Подтвердить
              </button>
            )}
            {["pending", "assigned"].includes(r.status) && (
              <button
                className="danger"
                onClick={() =>
                  confirm("Отменить заявку №" + r.id + "?") &&
                  act("requests/" + r.id + "/cancel", {})
                }
              >
                Отменить
              </button>
            )}
          </div>
        </article>
      ))}
      {!rows.length && (
        <div className="empty">
          <Route />
          <h3>{home ? "Нет активных заявок" : "Заявок не найдено"}</h3>
          <p>
            {filter || query
              ? "Измените параметры поиска"
              : "Создайте первую поездку между остановками"}
          </p>
          <button onClick={() => go("new")}>
            <Plus />
            Новая заявка
          </button>
        </div>
      )}
    </div>
  );
  return (
    <>
      {home ? (
        <>
          <div className="metrics">
            {[
              [Route, "Активные заявки", all.length],
              [
                BusFront,
                "На смене",
                available.length + " / " + s.vehicles.length,
              ],
              [Users, "В салоне", s.vehicles.reduce((a, v) => a + v.load, 0)],
              [
                Clock3,
                "В ожидании",
                all.filter((r) => r.status === "pending").length,
              ],
            ].map(([Icon, t, n]: any) => (
              <div className="panel metric" key={t}>
                <i>
                  <Icon />
                </i>
                <div>
                  <small>{t}</small>
                  <strong>{n}</strong>
                </div>
              </div>
            ))}
          </div>
          <div className="dash">
            <section className="panel stack">
              <div className="row">
                <h2>Карта перевозок</h2>
                <select
                  className="compact"
                  value={focus}
                  onChange={(e) => select(+e.target.value)}
                >
                  <option value={0}>Весь парк</option>
                  {s.vehicles.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.name}
                    </option>
                  ))}
                </select>
              </div>
              <MapView s={s} focus={focus} />
              <div className="row">
                <small className="inline">
                  <MapPin />
                  {s.city} · {Object.keys(s.stops).length} ост.
                </small>
                <button
                  onClick={async () => {
                    let x = await act("plans/recalculate", {});
                    if (x) D({ search: x });
                  }}
                >
                  <RefreshCw />
                  Пересчитать
                </button>
              </div>
            </section>
            <section className="panel stack">
              <div className="row">
                <h2>
                  Заявки <span className="count">{all.length}</span>
                </h2>
                <button className="link" onClick={() => go("rides")}>
                  Показать все
                </button>
              </div>
              {rides}
            </section>
          </div>
          <div className="panel stack">
            <h2>Транспорт на линии</h2>
            <Table
              cols={[
                "№",
                "Машина",
                "Водитель",
                "Позиция",
                "В салоне",
                "Маршрут",
                "Обновлено",
              ]}
              rows={s.vehicles.map((v) => [
                v.id,
                <button
                  className="link"
                  onClick={() => {
                    select(v.id);
                    scrollTo(0, 0);
                  }}
                >
                  {v.name}
                </button>,
                v.driver || "Нет смены",
                stop(s, v.pos),
                v.load + " / " + v.capacity,
                "v" + v.version + " · " + v.route.length + " соб.",
                fmt(v.gps_at || v.updated, true),
              ])}
            />
          </div>
        </>
      ) : (
        <section className="panel stack">
          <div className="inline filters">
            <Search />
            <input
              placeholder="Поиск по номеру или остановке"
              value={query}
              onChange={(e) => Q(e.target.value)}
            />
            <select className="compact" onChange={(e) => set(e.target.value)}>
              <option value="">Все статусы</option>
              {options(
                Object.fromEntries(Object.entries(statuses).slice(0, 7)),
              )}
            </select>
            <button onClick={() => sort(!asc)}>
              {asc ? "Сначала старые" : "Сначала новые"}
            </button>
          </div>
          {rides}
        </section>
      )}
      {dlg && (
        <Box
          title={dlg.search ? "Результат пересчёта" : "Заявка №" + dlg.r.id}
          close={() => D(null)}
        >
          {dlg.search ? (
            <p>
              F = {num(dlg.search.metrics.F, 6)} · Не назначено пассажиров{" "}
              {dlg.search.metrics.U} · Проверено планов{" "}
              {dlg.search.search.plans ?? 0}
            </p>
          ) : dlg.data ? (
            <Explain s={s} data={dlg.data} />
          ) : (
            <form
              className="stack"
              onSubmit={async (e) => {
                let x = form(e);
                if (
                  await act("plans/" + dlg.r.id + "/assign?vehicle=" + x.id, {})
                )
                  D(null);
              }}
            >
              <label>
                Транспорт
                <select name="id">
                  {s.vehicles.map((v) => (
                    <option key={v.id} value={v.id}>
                      {v.name} · {v.capacity} мест
                    </option>
                  ))}
                </select>
              </label>
              <button className="primary">Проверить и назначить</button>
            </form>
          )}
        </Box>
      )}
    </>
  );
}
export function Driver({ s, act }: Props) {
  let v = s.vehicles.find((v) => v.driver === s.login);
  if (!v)
    return (
      <form
        className="panel stack"
        onSubmit={(e) => {
          let x = form(e);
          act("vehicles/" + x.id + "/shift?start=true&hours=" + x.hours, {});
        }}
      >
        <h2>Начать смену</h2>
        <label>
          Свободная машина
          <select name="id" required>
            {s.vehicles.map((v) => (
              <option key={v.id} value={v.id}>
                {v.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Длительность, ч
          <input type="number" name="hours" defaultValue={8} min={1} max={24} />
        </label>
        <button className="primary" disabled={!s.vehicles.length}>
          Начать смену
        </button>
      </form>
    );
  let next = v.route[0],
    url = "vehicles/" + v.id + "/";
  return (
    <div className="split">
      <div className="stack">
        <div className="panel stack">
          <h2>
            {v.name} · № {v.id}
          </h2>
          <small>
            Смена до {fmt(v.end, true)} · В салоне {v.load} из {v.capacity} · v
            {v.version}
          </small>
          {!v.available && (
            <b className="note">Машина недоступна. Свяжитесь с диспетчером.</b>
          )}
          {next ? (
            <>
              <h3>{stop(s, next.stop)}</h3>
              <span>
                {statuses[next.kind]} · {next.seats} чел. · № {next.id}
              </span>
              <button
                className="primary"
                disabled={!v.available}
                onClick={() =>
                  act(url + "event", {
                    action: v!.arrived ? next.kind : "arrive",
                    version: v!.version,
                    event_key: crypto.randomUUID(),
                  })
                }
              >
                {!v.arrived
                  ? "Я на остановке"
                  : next.kind === "in"
                    ? "Подтвердить посадку"
                    : "Подтвердить высадку"}
              </button>
            </>
          ) : (
            <p>Нет назначенных заявок</p>
          )}
          <button
            onClick={() =>
              navigator.geolocation
                ? navigator.geolocation.getCurrentPosition(
                    (p) =>
                      act(
                        url +
                          "gps?lat=" +
                          p.coords.latitude +
                          "&lon=" +
                          p.coords.longitude,
                        {},
                      ),
                    () => alert("Нет доступа к геопозиции"),
                  )
                : alert("Геолокация недоступна")
            }
          >
            <Locate />
            Передать позицию
          </button>
          <button
            className="danger"
            onClick={() =>
              confirm("Изменить доступность транспорта?") &&
              act(url + "availability?available=" + !v!.available, {}, "PATCH")
            }
          >
            {v.available ? "Сообщить о поломке" : "Вернуть на линию"}
          </button>
          <button
            disabled={!!next}
            onClick={() => act(url + "shift?start=false", {})}
          >
            Завершить смену
          </button>
        </div>
        <div className="panel stack">
          <h2>Задания</h2>
          {v.route.map((x: Obj, i: number) => (
            <div className="row" key={i}>
              <b>
                {i + 1}. {stop(s, x.stop)}
              </b>
              <small>
                {fmt(x.eta)} · {statuses[x.kind]} · {x.seats} чел.
              </small>
            </div>
          ))}
        </div>
      </div>
      <div className="panel stack">
        <h2>Маршрут</h2>
        <MapView s={s} focus={v.id} />
        <small>
          Позиция по {v.gps_at ? "GPS" : "отметке остановки"} ·{" "}
          {fmt(v.gps_at || v.updated, true)}
        </small>
      </div>
    </div>
  );
}

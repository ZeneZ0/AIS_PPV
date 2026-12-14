import { useEffect, useState } from "react";
import { Plus, Pencil, BusFront } from "lucide-react";
import {
  Obj,
  Props,
  form,
  fmt,
  stop,
  Box,
  options,
  places,
  Table,
  roles,
  owns,
  profiles,
  api,
} from "./lib";
import { MapView } from "./Map";
const labels: Obj = {
  asphalt: "Асфальт",
  concrete: "Бетон",
  paving_stones: "Брусчатка",
  gravel: "Гравий",
  fine_gravel: "Мелкий гравий",
  compacted: "Уплотнённый грунт",
  ground: "Грунт",
  sand: "Песок",
  unknownSpeed: "Нет данных",
  roughCost: "Расходы на рыхлом покрытии, ×",
  km: "₽ за км",
  hour: "₽ за час",
  fee: "Активация, ₽",
  capacity: "Мест",
  wait: "Ожидание, с",
  extra: "Объезд, с",
  rho: "Доля объезда",
  batch: "Пакетное окно, с",
  fare: "Тариф, ₽",
  support: "Предприятие, ₽",
  municipal: "Бюджет, ₽",
  tco: "Владение ИС, ₽",
};
export const numbers = (keys: string[], p: Obj) => (
  <div className="fields">
    {keys.map((k) => (
      <label key={k}>
        {labels[k] || k}
        <input
          name={k}
          type="number"
          step="any"
          min={0}
          required
          defaultValue={p[k] ?? 0}
        />
      </label>
    ))}
  </div>
);
export function Settings({ s, act }: { s: Obj; act?: Props["act"] }) {
  const [w, W] = useState(s.params.weights);
  return (
    <>
      <div className="stack">
        <h3>Ограничения</h3>
        {numbers(["wait", "extra", "rho", "batch"], s.params)}
        <label>
          Дорожное покрытие
          <select name="surface" defaultValue={s.params.surface ?? 0}>
            <option value="0">Без поправки</option>
            <option value="1">Учесть в скорости и расходах</option>
          </select>
        </label>
        {act && (
          <details>
            <summary>Учебные коэффициенты и ограничения</summary>
            <p>
              Множители скорости от 0 (не включая) до 1. Множитель расходов от 1
              до 5. Значения модельные.
            </p>
            {numbers(
              [
                "asphalt",
                "concrete",
                "paving_stones",
                "gravel",
                "fine_gravel",
                "compacted",
                "ground",
                "sand",
                "unknownSpeed",
                "roughCost",
              ],
              {
                asphalt: 1,
                concrete: 0.95,
                paving_stones: 0.8,
                gravel: 0.65,
                fine_gravel: 0.6,
                compacted: 0.55,
                ground: 0.45,
                sand: 0.35,
                unknownSpeed: 1,
                roughCost: 1.15,
                ...s.params,
              },
            )}
            <label>
              Закрытый участок SUMO (очистите для снятия)
              <input name="closure" defaultValue={s.params.closure} />
            </label>
            <label>
              Источник подтверждения
              <input name="sourceNote" defaultValue={s.params.sourceNote} />
            </label>
            <label>
              Действует включительно до
              <input
                type="date"
                name="validUntil"
                defaultValue={s.params.validUntil}
              />
            </label>
          </details>
        )}
        <h3>Сценарные суммы</h3>
        {numbers(["fare", "support", "municipal", "tco"], s.params)}
        {act && (
          <>
            <h3>Критерии оптимизации</h3>
            <div className="inline">
              {Object.keys(profiles).map((k) => (
                <button type="button" key={k} onClick={() => W(s.profiles[k])}>
                  {profiles[k]}
                </button>
              ))}
            </div>
            <div className="fields">
              {["U", "C", "W", "D", "η"].map((k, i) => (
                <label key={k}>
                  {k}
                  <input
                    type="number"
                    name={"w" + i}
                    min={0}
                    max={1}
                    step="any"
                    value={w[i]}
                    onChange={(e) =>
                      W(
                        w.map((x: number, j: number) =>
                          i === j ? e.target.value : x,
                        ),
                      )
                    }
                    required
                  />
                </label>
              ))}
            </div>
            <small>
              U — необслуженные пассажиры, C — расходы, W — ожидание, D —
              объезд, η — загрузка. Сумма весов равна единице.
            </small>
            <h3>Масштабы нормирования</h3>
            {numbers(
              ["Uref", "Cref", "Wref", "Dref"],
              Object.fromEntries(
                ["U", "C", "W", "D"].map((k, i) => [
                  k + "ref",
                  s.params.refs[i],
                ]),
              ),
            )}
            <button className="primary">Сохранить параметры</button>
          </>
        )}
      </div>
    </>
  );
}
export function Admin({ s, act, page }: Props & { page: string }) {
  const [edit, E] = useState<Obj | null>(null),
    [rows, R] = useState<Obj[]>([]),
    [query, Q] = useState("");
  useEffect(() => {
    if (page === "audit")
      api("audit")
        .then(R)
        .catch((e) => alert(e.message));
  }, [page]);
  if (page === "settings")
    return (
      <form
        className="panel"
        onSubmit={(e) => {
          let x = form(e);
          act(
            "settings",
            {
              ...x,
              weights: [0, 1, 2, 3, 4].map((i) => +x["w" + i]),
              refs: ["U", "C", "W", "D"].map((k) => +x[k + "ref"]),
            },
            "PUT",
          );
        }}
      >
        <Settings s={s} act={act} />
      </form>
    );
  if (page === "audit")
    return (
      <div className="panel stack">
        <div className="row">
          <h2>Последние 500 действий</h2>
          <button onClick={() => api("audit").then(R)}>Обновить</button>
        </div>
        <input
          placeholder="Поиск по журналу"
          onChange={(e) => Q(e.target.value)}
        />
        <Table
          cols={["Время", "Участник", "Событие", "Объект", "Результат"]}
          rows={rows
            .filter((r) =>
              JSON.stringify(r).toLowerCase().includes(query.toLowerCase()),
            )
            .map((r) => [
              fmt(r.time, true),
              r.actor,
              r.action,
              r.object_id,
              r.result,
            ])}
        />
      </div>
    );
  if (page === "area")
    return (
      <>
        <div className="panel stack">
          <div className="row">
            <h2>
              {s.city} · {s.timezone}
            </h2>
            <select
              className="compact"
              value={s.network}
              onChange={(e) =>
                confirm("Сменить сеть и каталог транспорта?") &&
                act("networks/" + e.target.value, {})
              }
            >
              {s.networks.map((k: string) => (
                <option key={k}>{k}</option>
              ))}
            </select>
          </div>
          <small>
            Проверено по OSM и вхождению в автобусный маршрут. Полевой проверки
            нет. SHA-256 {s.hash}
          </small>
          <MapView s={s} />
        </div>
        <div className="panel">
          <Table
            cols={["Остановка", "Источник", "Широта", "Долгота", "Состояние"]}
            rows={Object.entries(s.stops).map(([k, r]) => [
              r.name,
              <a
                href={"https://www.openstreetmap.org/node/" + k}
                target="_blank"
                rel="noreferrer"
              >
                OSM {k}
              </a>,
              r.lat,
              r.lon,
              <button
                onClick={() =>
                  act("stops/" + k + "?active=" + !r.active, {}, "PATCH")
                }
              >
                {r.active ? "Отключить" : "Включить"}
              </button>,
            ])}
          />
        </div>
      </>
    );
  if (page === "users")
    return (
      <div className="panel stack">
        <div className="row">
          <h2>Учётные записи</h2>
          <button className="primary" onClick={() => E({})}>
            <Plus />
            Пользователь
          </button>
        </div>
        <Table
          cols={["Логин", "Роль", "Доступ", "Правка"]}
          rows={s.users.map((v) => [
            v.login,
            roles[v.role],
            v.active ? "Активен" : "Отключён",
            <button disabled={v.login === s.login} onClick={() => E(v)}>
              <Pencil />
            </button>,
          ])}
        />
        {edit && (
          <Box title="Учётная запись" close={() => E(null)}>
            <form
              className="stack"
              onSubmit={async (e) => {
                if (await act("users", form(e))) E(null);
              }}
            >
              <label>
                Логин
                <input
                  required
                  readOnly={!!edit.login}
                  defaultValue={edit.login}
                  name="login"
                  pattern="[A-Za-z0-9._\-]{3,48}"
                />
              </label>
              {!edit.login ? (
                <label>
                  Пароль
                  <input
                    required
                    minLength={10}
                    name="password"
                    type="password"
                  />
                </label>
              ) : (
                <label>
                  Состояние
                  <select name="active" defaultValue={String(edit.active)}>
                    <option value="true">Активен</option>
                    <option value="false">Отключён</option>
                  </select>
                </label>
              )}
              <label>
                Роль
                <select name="role" defaultValue={edit.role || "passenger"}>
                  {options(roles)}
                </select>
              </label>
              <button className="primary">Сохранить</button>
            </form>
          </Box>
        )}
      </div>
    );
  const admin = s.role === "admin";
  return (
    <>
      {admin && (
        <div className="row">
          <small>Расходы заданы для учебного сценария</small>
          <button className="primary" onClick={() => E({})}>
            <Plus />
            Добавить ТС
          </button>
        </div>
      )}
      <div className="cards">
        {s.vehicles.map((v) => (
          <div className="panel stack" key={v.id}>
            <div className="row">
              <h2 className="inline">
                <BusFront />
                {v.name}
              </h2>
              <span
                className={"badge " + (v.available ? "completed" : "missed")}
              >
                {v.available ? "Доступен" : "Отключён"}
              </span>
            </div>
            <small>
              {v.kind} · {v.ownership} · {v.carrier}
            </small>
            <div className="row">
              <b>{stop(s, v.pos)}</b>
              <span>
                {v.load} / {v.capacity} мест
              </span>
            </div>
            <small>
              {v.driver
                ? "Смена " + v.driver + " до " + fmt(v.end, true)
                : "Нет смены"}{" "}
              · Версия {v.version}
            </small>
            <div>
              {v.km} ₽/км · {v.hour} ₽/ч · {v.fee} ₽ за выход
            </div>
            {v.route.map((x: Obj, i: number) => (
              <small key={i}>
                {fmt(x.eta)} · {stop(s, x.stop)} · {x.kind === "in" ? "+" : "−"}
                {x.seats} · № {x.id}
              </small>
            ))}
            <div className="inline">
              <button
                onClick={() =>
                  confirm("Изменить доступность транспорта?") &&
                  act(
                    "vehicles/" +
                      v.id +
                      "/availability?available=" +
                      !v.available,
                    {},
                    "PATCH",
                  )
                }
              >
                {v.available ? "Отключить" : "Включить"}
              </button>
              {admin && (
                <>
                  <button onClick={() => E(v)}>
                    <Pencil />
                    Изменить
                  </button>
                  <button
                    className="danger"
                    onClick={() =>
                      confirm("Архивировать машину?") &&
                      act("vehicles/" + v.id, undefined, "DELETE")
                    }
                  >
                    В архив
                  </button>
                </>
              )}
            </div>
          </div>
        ))}
      </div>
      {edit && (
        <Box title="Карточка транспорта" close={() => E(null)}>
          <form
            className="stack"
            onSubmit={async (e) => {
              if (await act("vehicles", { ...form(e), id: edit.id })) E(null);
            }}
          >
            <label>
              Название
              <input name="name" required defaultValue={edit.name} />
            </label>
            <div className="two">
              <label>
                Тип
                <select name="kind" defaultValue={edit.kind}>
                  {["Легковой", "Минивэн", "Микроавтобус", "Автобус"].map(
                    (k) => (
                      <option key={k}>{k}</option>
                    ),
                  )}
                </select>
              </label>
              <label>
                Принадлежность
                <select name="ownership" defaultValue={edit.ownership}>
                  {owns.map((k) => (
                    <option key={k}>{k}</option>
                  ))}
                </select>
              </label>
            </div>
            <label>
              Перевозчик
              <input name="carrier" required defaultValue={edit.carrier} />
            </label>
            <label>
              Позиция
              <select name="pos" defaultValue={edit.pos}>
                {places(s)}
              </select>
            </label>
            {numbers(
              ["capacity", "km", "hour", "fee"],
              edit.id ? edit : { capacity: 4, km: 15, hour: 250, fee: 45 },
            )}
            <button className="primary">Сохранить</button>
          </form>
        </Box>
      )}
    </>
  );
}

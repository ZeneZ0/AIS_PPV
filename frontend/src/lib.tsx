import { useState, type ReactNode } from "react";
import { X, ArrowRight } from "lucide-react";
export type Obj = Record<string, any>;
export interface Data extends Obj {
  stops: Record<string, Obj>;
  vehicles: Obj[];
  requests: Obj[];
  users: Obj[];
  role: string;
  login: string;
}
export type Act = (
  url: string,
  body?: unknown,
  method?: string,
) => Promise<any>;
export type Props = { s: Data; act: Act };
export const roles: Obj = {
  dispatcher: "Диспетчер",
  passenger: "Пассажир",
  driver: "Водитель",
  admin: "Администратор",
};
export const statuses: Obj = {
  assigned: "Назначена",
  onboard: "В пути",
  pending: "Ожидает",
  missed: "Не обслужена",
  completed: "Выполнена",
  rejected: "Отклонена",
  cancelled: "Отменена",
  created: "Создана",
  confirmed: "Подтверждена",
  arrive: "Прибытие",
  in: "Посадка",
  out: "Высадка",
  running: "Выполняется",
  queued: "В очереди",
  done: "Завершено",
  error: "Ошибка",
  cancel: "Отмена",
};
export const profiles: Obj = {
  balanced: "Сбалансированный",
  social: "Социальный",
  economy: "Экономический",
};
export const methods: Obj = {
  fixed: "Регулярный",
  solo: "Индивидуальный",
  pool: "Вставка",
  dynamic: "Динамический",
};
export const owns = [
  "Собственный",
  "Муниципальный",
  "Привлечённый",
  "Корпоративный",
];
export const active = (r: Obj) =>
  ["assigned", "onboard", "pending"].includes(r.status);
export const num = (v: any, n = 2) =>
  v == null
    ? "—"
    : Number(v).toLocaleString("ru", { maximumFractionDigits: n });
export const form = (e: React.FormEvent<HTMLFormElement>) => {
  e.preventDefault();
  return Object.fromEntries(new FormData(e.currentTarget)) as Obj;
};
export const fmt = (v: any, day = false) =>
  !v
    ? "—"
    : new Date(typeof v === "number" ? v * 1000 : v).toLocaleString("ru", {
        hour: "2-digit",
        minute: "2-digit",
        ...(day ? { day: "2-digit", month: "2-digit" } : {}),
      });
export const vehicle = (s: Data, id: number) =>
  s.vehicles.find((v) => v.id === id)?.name || "ТС №" + id;
export const stop = (s: Data, k: string) => s.stops[k]?.name || k;
export function options(x: Obj) {
  return Object.entries(x).map(([k, v]) => (
    <option key={k} value={k}>
      {v}
    </option>
  ));
}
export function places(s: Data) {
  return options(
    Object.fromEntries(
      Object.entries(s.stops)
        .filter(([, v]) => v.verified && v.active)
        .map(([k, v]) => [k, v.name]),
    ),
  );
}
export async function api(
  url: string,
  body?: unknown,
  method = body ? "POST" : "GET",
  key?: string,
) {
  let r: Response;
  try {
    r = await fetch("/api/" + url, {
      method,
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer " + sessionStorage.ppv,
        ...(key ? { "Idempotency-Key": key } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
      signal: AbortSignal.timeout(30000),
    });
  } catch {
    throw Error("Нет ответа сервера. Проверьте связь и обновите данные.");
  }
  if (r.status === 401 && sessionStorage.ppv) {
    sessionStorage.removeItem("ppv");
    location.reload();
  }
  if (!r.ok)
    throw Error(
      (await r.json().catch(() => ({}))).detail ||
        "Сервер не подтвердил операцию",
    );
  return r.json();
}
export function Badge({ value }: { value: string }) {
  return <span className={"badge " + value}>{statuses[value] || value}</span>;
}
export function Box({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  return (
    <div
      className="veil"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      <section
        className="panel modal"
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        <div className="row">
          <h2>{title}</h2>
          <button className="icon" aria-label="Закрыть" onClick={close}>
            <X />
          </button>
        </div>
        {children}
      </section>
    </div>
  );
}
export function Table({ cols, rows }: { cols: string[]; rows: ReactNode[][] }) {
  let [sort, set] = useState(0);
  const sorted = sort
    ? [...rows].sort(
        (a, b) =>
          ("" + a[Math.abs(sort) - 1]).localeCompare(
            "" + b[Math.abs(sort) - 1],
            "ru",
            { numeric: true },
          ) * Math.sign(sort),
      )
    : rows;
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {cols.map((c, i) => (
              <th onClick={() => set(sort === i + 1 ? -sort : i + 1)} key={c}>
                {c}
                {Math.abs(sort) === i + 1 ? (sort > 0 ? " ↑" : " ↓") : ""}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((r, i) => (
            <tr key={i}>
              {r.map((v, j) => (
                <td key={j}>{v}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && <p>Нет записей</p>}
    </div>
  );
}
export function RideName({ s, r }: { s: Data; r: Obj }) {
  return (
    <b className="inline">
      {stop(s, r.origin)} <ArrowRight size={16} /> {stop(s, r.destination)}
    </b>
  );
}

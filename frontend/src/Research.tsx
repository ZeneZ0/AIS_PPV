import { useState, useEffect } from "react";
import {
  Download,
  Printer,
  FlaskConical,
  Play,
  Copy,
  ChartNoAxesCombined,
  CheckCircle,
  GitCompareArrows,
} from "lucide-react";
import {
  Obj,
  Props,
  form,
  fmt,
  Box,
  Badge,
  profiles,
  methods,
  api,
  num,
  options,
  Table,
  vehicle,
} from "./lib";
import { MapView } from "./Map";
import { Settings } from "./Admin";
const titles: Obj = {
  requests: "Поступило",
  served: "Перевезено",
  unserved: "Не обслужено",
  unfinished: "Незавершённые",
  cancelled: "Отменено пассажирами",
  people: "Спрос без отмен",
  rate: "Доля обслуживания",
  wait: "Среднее ожидание",
  maxWait: "Макс. ожидание",
  p95: "Ожидание p95",
  extra: "Средний объезд",
  distance: "Пробег",
  empty: "Пустой пробег",
  pkm: "Пассажирооборот",
  skm: "Предложено мест",
  eta: "Загрузка",
  used: "На линии",
  cost: "Эксплуатация",
  perPassenger: "На пассажира",
  perPkm: "На пассажиро-км",
  emptyCost: "Пустой пробег",
  support: "Предприятие",
  municipal: "Бюджет",
  revenue: "Выручка",
  tco: "Владение ИС",
  gap: "Дефицит",
  ms: "Работа алгоритма",
  F: "Критерий F",
  violations: "Выходы за ограничения",
};
const fleets: Obj = {
  mixed: "Смешанный",
  own: "Собственный",
  external: "Привлечённый",
  business: "С предприятием",
};
const keys = ["rate", "cost", "wait", "eta", "F", "violations"];
function save(data: Blob, name: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(data);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}
function Metrics({ values, units }: { values: Obj; units: Obj }) {
  return (
    <div className="cards results">
      {Object.keys(titles).map((k) => (
        <div key={k} className="panel stack">
          <small>{titles[k]}</small>
          <h2>
            {num(values[k], k === "F" ? 6 : 2)} <small>{units[k]}</small>
          </h2>
        </div>
      ))}
    </div>
  );
}
function Chart({
  labels,
  values,
  title,
}: {
  labels: string[];
  values: number[];
  title: string;
}) {
  const max = Math.max(0.00001, ...values.map((x) => Math.abs(x || 0)));
  return (
    <div className="panel stack chart">
      <h3>{title}</h3>
      {values.map((v, i) => (
        <div key={i} className="bar">
          <small>{labels[i]}</small>
          <span>
            <i style={{ width: (100 * Math.abs(v || 0)) / max + "%" }} />
          </span>
          <b>{num(v, 4)}</b>
        </div>
      ))}
    </div>
  );
}
function checks(name: string, ls: Obj, initial: string[]) {
  return (
    <div className="inline">
      {Object.keys(ls).map((k) => (
        <label key={k} className="inline">
          <input
            name={name}
            type="checkbox"
            value={k}
            defaultChecked={initial.includes(k)}
          />
          {ls[k]}
        </label>
      ))}
    </div>
  );
}
function Plan({ s, act, onCreate }: Props & { onCreate: (n: number) => void }) {
  return (
    <form
      className="stack"
      onSubmit={async (e) => {
        const fd = new FormData(e.currentTarget);
        let f = form(e);
        const values = (k: string) => String(f[k]).split(",").map(Number);
        const params = Object.fromEntries(
          [
            "wait",
            "extra",
            "rho",
            "batch",
            "tco",
            "fare",
            "support",
            "municipal",
            "surface",
          ].map((k) => [k, +f[k]]),
        );
        let r = await act("experiments", {
          ...f,
          methods: fd.getAll("methods"),
          profiles: fd.getAll("profiles"),
          fleets: fd.getAll("fleets"),
          kinds: fd.getAll("kinds"),
          rates: values("rates"),
          counts: values("counts"),
          params,
        });
        if (r) onCreate(r.id);
      }}
    >
      <p>
        Синтетический спрос. Сравнение на пяти остановках одной сети. При
        одинаковой интенсивности все варианты используют одни и те же заявки.
      </p>
      <h3>Способы перевозки</h3>
      {checks("methods", methods, Object.keys(methods))}
      <div className="fields">
        {[
          ["people", "Лимит пассажиров", 12, 150],
          ["minutes", "Горизонт, мин", 15, 180],
          ["seed", "Зерно", 42, 2000000000],
          ["repeat", "Повторов", 1, 20],
          ["drivers", "Водителей", 4, 12],
        ].map(([k, l, v, max]) => (
          <label key={k}>
            {l}
            <input
              name={String(k)}
              type="number"
              defaultValue={v}
              min={k === "minutes" ? 5 : 1}
              max={max}
              required
            />
          </label>
        ))}
      </div>
      <div className="two">
        <label>
          Число машин
          <input name="counts" defaultValue="2" required />
        </label>
        <label>
          Заявок в час
          <input name="rates" defaultValue="60" required />
        </label>
      </div>
      <small>
        Для сравнения введите несколько значений через запятую. Не более 80
        прогонов за серию.
      </small>
      <label>
        Распределение
        <select name="distribution">
          {options({
            uniform: "Пуассоновский поток",
            peak: "Пик в начале периода",
          })}
        </select>
      </label>
      <h3>Состав парка</h3>
      {checks("fleets", fleets, ["mixed"])}
      <small>Классы машин. Пустой выбор разрешает все классы.</small>
      {checks(
        "kinds",
        Object.fromEntries(
          [...new Set<string>(s.vehicles.map((v) => v.kind))].map((k) => [
            k,
            k,
          ]),
        ),
        [],
      )}
      <h3>Оптимизация</h3>
      {checks("profiles", profiles, ["balanced"])}
      <details>
        <summary>Ограничения и экономика</summary>
        <br />
        <div className="stack">
          <label>
            Множитель ставок парка
            <input
              type="number"
              min=".01"
              max="100"
              step="any"
              name="multiplier"
              defaultValue={1}
            />
          </label>
          <Settings s={s} />
        </div>
      </details>
      <button className="primary">
        <Play />
        Запустить в SUMO
      </button>
    </form>
  );
}
export function Research({ s, act, page }: Props & { page: string }) {
  const [trace, V] = useState<Obj | null>(null);
  const [id, I] = useState(0),
    [list, L] = useState<Obj[]>([]),
    [data, D] = useState<Obj | null>(null),
    [newPlan, N] = useState(false),
    [bench, B] = useState<Obj | null>(null),
    [detail, G] = useState(0),
    [err, E] = useState(""),
    [period, range] = useState("");
  const lab = page === "lab";
  useEffect(() => {
    let stale = false;
    async function refresh() {
      try {
        if (!lab) {
          let x = await api("report?" + period);
          if (!stale) D(x);
          return;
        }
        let l = await api("experiments");
        if (stale) return;
        L(l);
        if (l.length && !id) {
          I(l[0].id);
          return;
        }
        if (id) {
          const d = await api("experiments/" + id);
          if (!stale) {
            D(d);
            E("");
          }
        }
      } catch (e: any) {
        E(e.message);
      }
    }
    refresh();
    let a = setInterval(refresh, lab ? 2500 : 8000);
    return () => {
      stale = true;
      clearInterval(a);
    };
  }, [id, period, lab]);
  const root = "experiments/" + id;
  async function download(path: string) {
    try {
      let r = await fetch("/api/" + root + "/" + path, {
        headers: { Authorization: "Bearer " + sessionStorage.ppv },
      });
      if (!r.ok) throw Error("Файл недоступен");
      save(await r.blob(), "SUMO-" + id + (path === "csv" ? ".csv" : ".zip"));
    } catch (e: any) {
      E(e.message);
    }
  }
  function select(id: number) {
    I(id);
    G(0);
    D(null);
    N(false);
  }
  if (!lab)
    return (
      <>
        <div className="panel stack">
          <form
            className="inline"
            onSubmit={(e) => {
              let f = form(e);
              range(
                new URLSearchParams(
                  Object.entries(f)
                    .filter(([, v]) => v)
                    .map(([k, v]) => [k, new Date(v).toISOString()]),
                ).toString(),
              );
              E("");
            }}
          >
            <label>
              Начало
              <input type="datetime-local" name="start" />
            </label>
            <label>
              Конец, исключая
              <input type="datetime-local" name="end" />
            </label>
            <button className="primary">Применить</button>
            <button type="button" onClick={() => window.print()}>
              <Printer />
              Отчёт
            </button>
            <button
              type="button"
              onClick={() =>
                data &&
                save(
                  new Blob([
                    "\uFEFFПериод;Метрика;Значение;Единица\n" +
                      Object.keys(titles)
                        .map((k) =>
                          [
                            decodeURIComponent(period) || "Всё время",
                            titles[k],
                            data.values[k],
                            data.units[k],
                          ].join(";"),
                        )
                        .join("\n"),
                  ]),
                  "PPV.csv",
                )
              }
            >
              <Download />
              CSV
            </button>
          </form>
          <small>
            Оперативные данные · {decodeURIComponent(period) || "Всё время"}.
            Заявки по времени готовности, пробег по отметкам прибытия. Расходы
            расчётные. Ожидание по завершившим поездку пассажирам.
          </small>
          {err && <p className="danger">{err}</p>}
        </div>
        {data && (
          <>
            <Metrics values={data.values} units={data.units} />
            <div className="panel stack">
              <h2>По машинам</h2>
              <Table
                cols={[
                  "Транспорт",
                  "Пробег, км",
                  "Пустой, км",
                  "Оборот, пасс.·км",
                  "Расходы, ₽",
                ]}
                rows={data.vehicles.map((v: Obj) => [
                  vehicle(s, v.id),
                  num(v.metres / 1000),
                  num(v.empty / 1000),
                  num(v.pkm / 1000),
                  num(v.cost),
                ])}
              />
            </div>
          </>
        )}
      </>
    );
  const exp = data?.experiment,
    means: Obj[] = data?.means || [],
    rows: Obj[] = data?.rows || [],
    done = rows.filter((r) => r.state === "done"),
    units = data?.units;
  const names = means.map((x) => {
    let r = rows.find((y) => y.id === x.id)!;
    return (
      "#" +
      x.id +
      " " +
      methods[r.method] +
      " · " +
      r.count +
      " ТС · " +
      r.intensity +
      "/ч · " +
      fleets[r.composition] +
      " · " +
      profiles[r.profile]
    );
  });
  return (
    <>
      <div className="row">
        <button onClick={async () => B((await act("benchmark", {})) || null)}>
          <GitCompareArrows />
          Точный эталон
        </button>
        <button className="primary" onClick={() => N(true)}>
          <PlusIcon />
          Новая серия
        </button>
      </div>
      {err && <div className="danger">{err}</div>}
      {!list.length && (
        <div className="empty panel">
          <FlaskConical />
          <h2>Сравнение перевозок в SUMO</h2>
          <p>
            Задайте спрос, парк и критерии оптимизации для первого исследования.
          </p>
          <button onClick={() => N(true)}>План эксперимента</button>
        </div>
      )}
      {list.length > 0 && (
        <select value={id} onChange={(e) => select(+e.target.value)}>
          {list.map((r) => (
            <option key={r.id} value={r.id}>
              Серия №{r.id} · {fmt(r.created, true)} ·{" "}
              {
                (
                  {
                    done: "Готово",
                    running: "Выполняется",
                    error: "Ошибка",
                    queued: "В очереди",
                    cancelled: "Отмена",
                    cancel: "Остановка",
                  } as Obj
                )[r.state]
              }
            </option>
          ))}
        </select>
      )}
      {exp && (
        <>
          <section className="panel stack">
            <div className="row">
              <h2>Серия №{id} · SUMO</h2>
              <Badge value={exp.state} />
            </div>
            <p>
              Синтетический спрос · {rows[0].minutes} мин · Сеть{" "}
              {exp.network_id} · Прогоны {done.length} из {rows.length}
            </p>
            <progress value={done.length} max={rows.length} />
            {exp.error && <p className="danger">{exp.error}</p>}
            <div className="inline">
              {["running", "queued"].includes(exp.state) ? (
                <button onClick={() => act(root + "/cancel", {})}>
                  Остановить
                </button>
              ) : (
                <button
                  onClick={async () => {
                    let x = await act(root + "/repeat", {});
                    if (x) select(x.id);
                  }}
                >
                  <Copy />
                  Повторить
                </button>
              )}
              <button onClick={() => download("csv")}>
                <Download />
                CSV
              </button>
              <button onClick={() => download("files")}>Артефакты</button>
              <button onClick={() => window.print()}>
                <Printer />
                Отчёт
              </button>
            </div>
            <small>
              Средние по успешным прогонам. При различном спросе и доле
              обслуживания прямое сравнение расходов ограничено. F сопоставима
              только при одинаковых весах и масштабах.
            </small>
          </section>
          {means.length > 0 && (
            <>
              <div className="cards">
                {keys.map((k) => (
                  <Chart
                    key={k}
                    title={titles[k] + " · " + units[k]}
                    values={means.map((a) => a[k])}
                    labels={names}
                  />
                ))}
              </div>
              <div className="panel stack">
                <h2>По сценариям</h2>
                <Table
                  cols={["Сценарий", ...keys.map((k) => titles[k]), "Метрики"]}
                  rows={means.map((r, j) => [
                    names[j],
                    ...keys.map((k) => num(r[k], 4)),
                    <button onClick={() => G(r.id)}>Открыть</button>,
                  ])}
                />
                <h2>Парные различия</h2>
                <small>
                  Первый сценарий минус второй на одном зерне. Интервал
                  Стьюдента 95% при n ≥ 5, если разности независимы и
                  приблизительно нормальны.
                </small>
                <Table
                  cols={[
                    "Пара",
                    "Показатель",
                    "Пар",
                    "Средняя разность",
                    "± 95%",
                  ]}
                  rows={data!.pairs.map((a: Obj) => [
                    "#" + a.left + " − #" + a.right,
                    titles[a.code] + " · " + units[a.code],
                    a.n,
                    num(a.mean, 5),
                    num(a.margin, 5),
                  ])}
                />
              </div>
              <div className="panel stack">
                <h2>Прогоны</h2>
                <Table
                  cols={[
                    "Сценарий",
                    "Зерно",
                    "Состояние",
                    "Человек",
                    "Обслужено",
                    "Без поездки",
                    "Не завершено",
                    "Затраты, ₽",
                    "Поездки",
                  ]}
                  rows={rows.map((r) => [
                    r.id,
                    r.seed,
                    <Badge value={r.state} />,
                    r.people,
                    r.served,
                    r.unserved,
                    r.unfinished,
                    num(r.cost),
                    r.state === "done" && (
                      <button
                        onClick={async () =>
                          V(
                            (await act(
                              "attempts/" + r.attempt + "/trace",
                              undefined,
                              "GET",
                            )) || null,
                          )
                        }
                      >
                        Детали
                      </button>
                    ),
                  ])}
                />
              </div>
              {detail > 0 && (
                <Box
                  title={"Средние по сценарию №" + detail}
                  close={() => G(0)}
                >
                  <Metrics
                    values={means.find((x) => x.id === detail)!}
                    units={units}
                  />
                </Box>
              )}
            </>
          )}
        </>
      )}
      {trace && (
        <Box title="Данные прогона SUMO" close={() => V(null)}>
          <div className="stack">
            {trace.input.network === s.network && (
              <>
                <h3>Положение транспорта при движении</h3>
                <MapView
                  s={{
                    ...s,
                    vehicles: [],
                    stops: Object.fromEntries(
                      Object.entries(s.stops).filter(([id]) =>
                        trace.input.corridor.includes(id),
                      ),
                    ),
                  }}
                  samples={trace.movement}
                />
                <small>
                  Позиции из TraCI каждые 15 секунд. Цвет точек соответствует
                  номеру машины. Показаны только интервалы движения.
                </small>
              </>
            )}
            <h3>Эксплуатационные расходы</h3>
            <Table
              cols={[
                "ТС",
                "Пробег, км",
                "Пустой, км",
                "Пасс.·км",
                "Расходы, ₽",
              ]}
              rows={trace.costs.map((v: Obj) => [
                v.id,
                num(v.metres / 1000),
                num(v.empty / 1000),
                num(v.pkm / 1000),
                num(v.cost),
              ])}
            />
            <h3>Синтетические заявки</h3>
            <Table
              cols={[
                "№",
                "Состояние",
                "ТС",
                "Готов, с",
                "Посадка, с",
                "Высадка, с",
                "Напрямую, с",
                "Объезд, с",
              ]}
              rows={trace.trips.map((r: Obj) => [
                r.id,
                <Badge value={r.status} />,
                r.vehicle || "—",
                r.ready,
                r.picked ?? "—",
                r.finished ?? "—",
                r.direct,
                r.finished != null
                  ? Math.max(0, r.finished - r.picked - r.direct)
                  : "—",
              ])}
            />
          </div>
        </Box>
      )}
      {newPlan && (
        <Box title="План эксперимента" close={() => N(false)}>
          <Plan s={s} act={act} onCreate={select} />
        </Box>
      )}
      {bench && (
        <Box title="Проверка на трёх заявках" close={() => B(null)}>
          <div className="stack">
            <p>
              Три группы на одной матрице OSRM. Эталон минимизирует исходную F с
              возможностью пропуска неподтверждённых заявок. Эвристики отдают
              приоритет обслуживанию.
            </p>
            <Chart
              title="Значение F"
              values={bench.results.map((r: Obj) => r.F)}
              labels={["Вставка", "Глобальный поиск", "Полный перебор"]}
            />
            <Table
              cols={[
                "Метод",
                "F",
                "U, чел.",
                "C, ₽",
                "W, пасс.·мин",
                "D, пасс.·мин",
                "η, %",
                "Время, мс",
              ]}
              rows={bench.results.map((r: Obj, i: number) => [
                ["Вставка", "Поиск", "Перебор"][i],
                num(r.F, 6),
                r.U,
                num(r.C),
                num(r.W),
                num(r.D),
                r.eta == null ? "—" : num(100 * r.eta),
                num(r.ms),
              ])}
            />
          </div>
        </Box>
      )}
    </>
  );
}
function PlusIcon() {
  return <FlaskConical />;
}

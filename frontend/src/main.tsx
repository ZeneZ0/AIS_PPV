import { Component, type ReactNode, useEffect, useState, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  MapPin,
  UserRound,
  Headset,
  ShieldCheck,
  CarFront,
  ArrowRight,
  Plus,
  Menu,
  LogOut,
  Sun,
  Moon,
  BusFront,
  Settings2,
  ClipboardList,
  FlaskConical,
  ChartNoAxesCombined,
  Map as MapIcon,
  Users,
  CalendarPlus,
  History,
  Check,
  Radio,
  Info,
  X,
  LoaderCircle,
} from "lucide-react";
import "@fontsource-variable/manrope/index.css";
import { roles, Data, Obj, api, form, Act } from "./lib";
import { Operations, Driver } from "./Operations";
import { Admin } from "./Admin";
import { Research } from "./Research";
import "./style.css";
const nav: Obj = {
  home: ["Диспетчерская", MapIcon],
  rides: ["Заявки", ClipboardList],
  new: ["Новая поездка", CalendarPlus],
  fleet: ["Транспорт", BusFront],
  lab: ["Исследования", FlaskConical],
  report: ["Аналитика", ChartNoAxesCombined],
  settings: ["Параметры", Settings2],
  area: ["Территория", MapIcon],
  users: ["Пользователи", Users],
  audit: ["Аудит", History],
  drive: ["Текущий рейс", BusFront],
};
const menus: Record<string, string[]> = {
  dispatcher: ["home", "rides", "fleet", "lab", "report"],
  passenger: ["new", "rides"],
  driver: ["drive"],
  admin: ["fleet", "users", "area", "settings", "audit"],
};
const demo: Obj = {
  dispatcher: [Headset, "Управление поездками"],
  passenger: [UserRound, "Заказ поездки"],
  driver: [CarFront, "Маршрут и смена"],
  admin: [ShieldCheck, "Настройки системы"],
};
function Logo() {
  return (
    <div className="logo">
      <img src="/icon.svg" width="42" alt="" />
      АИС ППВ
    </div>
  );
}
function Entry({ load }: { load: () => void }) {
  let [cfg, C] = useState<Obj>({}),
    [mode, M] = useState(""),
    [role, R] = useState("dispatcher"),
    [err, E] = useState(""),
    [busy, B] = useState(false);
  useEffect(() => {
    api("public")
      .then((x) => {
        C(x);
        M(x.demo ? "demo" : "auth");
      })
      .catch((e) => E(e.message));
  }, []);
  async function login(e: React.FormEvent<HTMLFormElement>) {
    let x = form(e);
    B(true);
    E("");
    try {
      if (mode === "register") await api("register", x);
      const r = await api(
        "login",
        mode === "demo" ? { login: x.account || role } : x,
      );
      sessionStorage.ppv = r.token;
      load();
    } catch (e: any) {
      E(e.message);
    } finally {
      B(false);
    }
  }
  return (
    <div className="entry">
      <div className="left">
        <div className="row">
          <Logo />
          <span className="inline city">
            <MapPin />
            {cfg.city || "Балей"}
          </span>
        </div>
        <form onSubmit={login} className="entryForm">
          <h1>{mode === "register" ? "Регистрация" : "Вход в систему"}</h1>
          <p>
            {mode === "demo"
              ? "Выберите роль для работы в системе"
              : mode === "register"
                ? "Создание профиля пассажира"
                : "Перевозки по вызову"}
          </p>
          {mode === "demo" ? (
            <>
              <div className="roles">
                {Object.entries(demo).map(([k, [Icon, d]]) => (
                  <button
                    type="button"
                    key={k}
                    className={k === role ? "chosen" : ""}
                    aria-pressed={k === role}
                    onClick={() => R(k)}
                  >
                    <Icon />
                    <b>{roles[k]}</b>
                    <small>{d}</small>
                    {role === k && (
                      <i>
                        <Check />
                      </i>
                    )}
                  </button>
                ))}
              </div>
              {["driver", "passenger"].includes(role) && (
                <select aria-label="Учётная запись" key={role} name="account">
                  {(role === "driver"
                    ? ["driver", "driver2", "driver3", "driver4"]
                    : ["passenger", "passenger2"]
                  ).map((x) => (
                    <option key={x}>{x}</option>
                  ))}
                </select>
              )}
            </>
          ) : (
            <div className="stack">
              <label>
                Логин
                <input
                  name="login"
                  required
                  autoComplete="username"
                  minLength={3}
                />
              </label>
              <label>
                Пароль
                <input
                  type="password"
                  name="password"
                  required
                  minLength={10}
                  autoComplete={
                    mode === "register" ? "new-password" : "current-password"
                  }
                />
              </label>
            </div>
          )}
          {err && <p className="danger">{err}</p>}
          <button disabled={busy || !mode} className="primary enter">
            {mode === "register" ? "Зарегистрироваться" : "Войти"}
            <ArrowRight />
          </button>
          <div className="inline switches">
            {cfg.demo && (
              <button
                type="button"
                className="link"
                onClick={() => M(mode === "demo" ? "auth" : "demo")}
              >
                {mode === "demo" ? "Вход по логину" : "Выбор роли"}
              </button>
            )}
            <button
              type="button"
              className="link"
              onClick={() => M(mode === "register" ? "auth" : "register")}
            >
              {mode === "register" ? "Уже есть аккаунт" : "Регистрация"}
            </button>
          </div>
          {!mode && err && (
            <button type="button" onClick={() => location.reload()}>
              Повторить
            </button>
          )}
        </form>
        <small className="inline footer">
          <Info />
          {cfg.demo
            ? "Учебный стенд · Данные для демонстрации"
            : "АИС ППВ · Версия 1.0"}
        </small>
      </div>
      <div
        className="poster"
        role="img"
        aria-label="Автобус на дороге в Забайкалье"
      />
    </div>
  );
}
function App() {
  const [s, S] = useState<Data | null>(null),
    [page, P] = useState(""),
    [menu, M] = useState(false),
    [busy, B] = useState(false),
    [night, N] = useState(localStorage.night === "1"),
    [toast, T] = useState(""),
    [offline, O] = useState(false);
  let lock = useRef(false),
    seq = useRef(0),
    timer = useRef(0),
    last = useRef("");
  function note(t: string) {
    T(t);
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => T(""), 5500);
  }
  async function load() {
    if (!sessionStorage.ppv) return;
    let id = ++seq.current;
    try {
      const x: Data = await api("state");
      if (id !== seq.current) return;
      if (x.role === "passenger") {
        let signature = JSON.stringify(
          x.requests.map((r) => [r.id, r.status, r.vehicle, r.eta]),
        );
        if (last.current && last.current !== signature)
          note("Состояние поездок обновлено");
        last.current = signature;
      }
      S(x);
      O(false);
      P((p) =>
        menus[x.role].includes(p) || (x.role === "dispatcher" && p === "new")
          ? p
          : menus[x.role][0],
      );
    } catch (e: any) {
      O(true);
      if (!s) note(e.message);
    }
  }
  useEffect(() => {
    load();
    const interval = setInterval(() => {
      if (!lock.current && !document.hidden) load();
    }, 4000);
    return () => clearInterval(interval);
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = night ? "dark" : "light";
    localStorage.night = night ? "1" : "0";
  }, [night]);
  const act: Act = async (url, body: any, method) => {
    if (lock.current) return;
    lock.current = true;
    B(true);
    try {
      const r = await api(url, body, method, body?._key);
      if (method !== "GET") {
        await load();
        note(
          r.ids
            ? "Заявка №" + r.id + " создана"
            : r.incident
              ? "Диспетчер уведомлён о поломке"
              : "Изменения сохранены",
        );
      }
      return r;
    } catch (e: any) {
      note(e.message);
      await load();
    } finally {
      lock.current = false;
      B(false);
    }
  };
  function go(p: string) {
    P(p);
    M(false);
    scrollTo(0, 0);
  }
  if (!s || !page)
    return (
      <>
        <Entry load={load} />
        {toast && <div className="toast">{toast}</div>}
      </>
    );
  const label = (k: string) =>
    s.role === "passenger" && k === "rides" ? "Мои поездки" : nav[k][0];
  return (
    <div className="shell">
      {menu && <div className="shade" onClick={() => M(false)} />}
      <aside className={menu ? "open" : ""}>
        <Logo />
        <div className="place inline">
          <MapPin />
          {s.city}
        </div>
        <nav>
          {menus[s.role].map((k) => {
            let Icon = nav[k][1];
            return (
              <button
                key={k}
                onClick={() => go(k)}
                className={
                  page === k || (page === "new" && k === "home")
                    ? "current"
                    : ""
                }
              >
                <Icon />
                {label(k)}
              </button>
            );
          })}
        </nav>
        <div className="account">
          <div className="inline">
            <i>
              <UserRound />
            </i>
            <div>
              <b>{roles[s.role]}</b>
              <small>{s.login}</small>
            </div>
          </div>
          <button
            onClick={async () => {
              try {
                await api("logout", {});
              } finally {
                sessionStorage.removeItem("ppv");
                location.reload();
              }
            }}
          >
            <LogOut />
            Выйти
          </button>
        </div>
      </aside>
      <main>
        <header>
          <div className="inline">
            <button
              className="icon burger"
              onClick={() => M(true)}
              aria-label="Меню"
            >
              <Menu />
            </button>
            <h1>{label(page)}</h1>
          </div>
          <div className="inline">
            <span className={"inline sync " + (offline ? "danger" : "good")}>
              <Radio />
              {offline ? "Нет связи" : "На связи"}
            </span>
            <button
              className="icon"
              title="Сменить тему"
              onClick={() => N(!night)}
            >
              {night ? <Sun /> : <Moon />}
            </button>
            {s.role === "dispatcher" && ["home", "rides"].includes(page) && (
              <button className="primary" onClick={() => go("new")}>
                <Plus />
                Новая заявка
              </button>
            )}
          </div>
        </header>
        {offline && (
          <div className="note">
            Связь потеряна. Информация может быть устаревшей.
          </div>
        )}
        <div key={page} className="content">
          <SectionBoundary>
            {["home", "rides", "new"].includes(page) ? (
              <Operations {...{ s, act, page, go }} />
            ) : page === "drive" ? (
              <Driver {...{ s, act }} />
            ) : ["lab", "report"].includes(page) ? (
              <Research {...{ s, act, page }} />
            ) : (
              <Admin {...{ s, act, page }} />
            )}
          </SectionBoundary>
        </div>
      </main>
      {toast && (
        <div className="toast" role="status">
          {toast}
          <button className="icon" onClick={() => T("")}>
            <X />
          </button>
        </div>
      )}
      {busy && (
        <div className="busy">
          <LoaderCircle />
        </div>
      )}
    </div>
  );
}
class SectionBoundary extends Component<{ children: ReactNode }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? (
      <section role="alert" className="panel stack">
        <h2>Раздел не открылся</h2>
        <p>
          Проверьте связь. Перед повторной отправкой проверьте список заявок.
        </p>
        <button onClick={() => this.setState({ failed: false })}>
          Открыть заново
        </button>
      </section>
    ) : (
      this.props.children
    );
  }
}
createRoot(document.getElementById("root")!).render(<App />);
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js");

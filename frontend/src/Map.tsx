import { useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { api, fmt, Data, Obj } from "./lib";
import { LocateFixed, Maximize2, Minimize2 } from "lucide-react";
const palette: Obj = {
  residential: "#fff",
  service: "#fff",
  tertiary: "#ffe0a6",
  secondary: "#ffcb7c",
  unclassified: "#fff",
  track: "#ded5bf",
  building: "#d8d6cb",
  industrial: "#e6dfda",
  water: "#96d1ec",
  river: "#96d1ec",
  stream: "#a1d6eb",
  forest: "#bbddbf",
  wood: "#bedfc3",
  park: "#b8dcb9",
  grass: "#badab8",
  quarry: "#e4ddce",
};
function draw(map: L.Map, roads: any[]) {
  const canvas = L.DomUtil.create(
    "canvas",
    "leaflet-zoom-hide",
    map.getPane("mapPane"),
  );
  canvas.style.cssText = "position:absolute;pointer-events:none;z-index:190";
  function update() {
    let size = map.getSize();
    let z = map.getZoom();
    let c = canvas.getContext("2d")!;
    canvas.width = size.x * 2;
    canvas.height = size.y * 2;
    canvas.style.width = size.x + "px";
    canvas.style.height = size.y + "px";
    L.DomUtil.setPosition(canvas, map.containerPointToLayerPoint([0, 0]));
    c.scale(2, 2);
    const labels: any[] = [];
    for (let [kind, name, coords] of roads) {
      const color = palette[kind];
      if (!color || (kind === "building" && z < 14)) continue;
      const area = [
        "building",
        "water",
        "forest",
        "wood",
        "park",
        "grass",
        "industrial",
        "quarry",
      ].includes(kind);
      const big = ["secondary", "tertiary"].includes(kind);
      const pts = coords.map(([x, y]: number[]) =>
        map.latLngToContainerPoint([y, x]),
      );
      c.beginPath();
      for (let pt of pts) c.lineTo(pt.x, pt.y);
      if (area) {
        c.fillStyle = color;
        c.fill();
        continue;
      }
      c.lineCap = "round";
      c.lineJoin = "round";
      c.lineWidth =
        (kind === "river" ? 13 : big ? 6 : kind === "service" ? 1.5 : 3) *
        Math.max(0.5, 2 ** ((z - 14) * 0.6));
      c.strokeStyle = color;
      c.stroke();
      if (name && z >= 14 && (big || kind === "residential") && pts.length > 1)
        labels.push([name, pts[Math.floor(pts.length / 2)]]);
    }
    const used: any[] = [];
    c.font = "11px Manrope Variable, sans-serif";
    c.textAlign = "center";
    for (let [n, p] of labels) {
      if (
        used.some(([x, y]) => Math.abs(p.x - x) < 135 && Math.abs(p.y - y) < 65)
      )
        continue;
      used.push([p.x, p.y]);
      c.lineWidth = 3;
      c.strokeStyle = "#ffffffec";
      c.strokeText(n, p.x, p.y);
      c.fillStyle = "#748381";
      c.fillText(n, p.x, p.y);
    }
  }
  roads.sort(
    ([k], [j]) =>
      Number(
        [
          "building",
          "residential",
          "service",
          "secondary",
          "tertiary",
        ].includes(k),
      ) -
      Number(
        [
          "building",
          "residential",
          "service",
          "secondary",
          "tertiary",
        ].includes(j),
      ),
  );
  update();
  map.on("moveend resize", update);
}
export function MapView({
  s,
  onPick,
  pair,
  focus,
  samples,
}: {
  samples?: number[][];
  s: Data;
  onPick?: (id: string) => void;
  pair?: string[];
  focus?: number;
}) {
  const ref = useRef<HTMLDivElement>(null),
    map = useRef<L.Map | null>(null),
    [wide, set] = useState(false),
    [err, error] = useState(""),
    [routes, path] = useState<Obj[]>([]),
    [index, choose] = useState(0),
    [vehicle, V] = useState("0"),
    [layer, show] = useState("");
  const selected = routes[index],
    line = selected?.points ?? [];
  const pt = (k: string): L.LatLngTuple => [s.stops[k].lat, s.stops[k].lon];
  function fit() {
    let keys = Object.keys(s.stops);
    let pts = keys.map(pt);
    if (focus) {
      let v = s.vehicles.find((v) => v.id === focus);
      if (v) pts = [pt(v.pos), ...v.route.map((r: Obj) => pt(r.stop))];
    }
    if (pair?.every(Boolean)) pts = pair.map(pt);
    if (pts.length)
      map.current?.fitBounds(L.latLngBounds(pts), {
        padding: [35, 40],
        maxZoom: 15,
        animate: false,
      });
  }
  useEffect(() => {
    const m = L.map(ref.current!, {
      zoomControl: false,
      preferCanvas: true,
      zoomSnap: 0.1,
      minZoom: 11,
      maxZoom: 18,
      attributionControl: false,
    });
    map.current = m;
    fit();
    L.control.zoom({ position: "topright" }).addTo(m);
    L.control
      .attribution({ prefix: false })
      .addAttribution(
        '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap</a> · ODbL',
      )
      .addTo(m);
    api("roads/" + s.network)
      .then((r) => {
        if (map.current === m) draw(m, r);
      })
      .catch((e) => error(e.message));
    let ro = new ResizeObserver(() => m.invalidateSize());
    ro.observe(ref.current!);
    return () => {
      ro.disconnect();
      m.remove();
      map.current = null;
    };
  }, [s.network]);
  useEffect(() => {
    let stale = false;
    fit();
    path([]);
    choose(0);
    error("");
    if (pair?.every(Boolean) && pair[0] !== pair[1])
      api("alternatives?a=" + pair[0] + "&b=" + pair[1] + "&vehicle=" + vehicle)
        .then((x) => {
          if (!stale) path(x);
        })
        .catch((e) => {
          if (!stale) error(e.message);
        });
    return () => {
      stale = true;
    };
  }, [pair?.join(), focus, vehicle, s.network, JSON.stringify(s.params)]);
  useEffect(() => {
    let m = map.current!;
    let g = L.layerGroup().addTo(m);
    function route(coords: number[][], color: string) {
      if (coords.length > 1) {
        let pts = coords.map(([x, y]) => [y, x] as L.LatLngTuple);
        L.polyline(pts, { weight: 9, color: "white" }).addTo(g);
        L.polyline(pts, { weight: 5, color, opacity: 0.94 }).addTo(g);
      }
    }
    s.vehicles.forEach((v) => {
      if (!focus || v.id === focus)
        route(v.path, ["#096c65", "#ea8740", "#6c59df", "#2674c8"][v.id % 4]);
    });
    routes.forEach((r, i) => {
      if (i !== index)
        L.polyline(
          r.points.map(([x, y]: number[]) => [y, x]),
          { color: "#59677c", weight: 4, dashArray: "6 6" },
        ).addTo(g);
    });
    route(line, "#00746b");
    if (layer)
      selected?.segments.forEach((seg: Obj) => {
        const signs = Object.entries(seg.limits).map(([k, v]) => k + "=" + v);
        if (seg.signal) signs.push("Светофор (+12 с)");
        if (layer === "rules" && !signs.length) return;
        const color =
          layer === "rules"
            ? "#c83a48"
            : seg.group === "hard"
              ? "#08764c"
              : seg.group === "loose"
                ? "#bd6312"
                : "#646a85";
        L.polyline(
          seg.points.map(([x, y]: number[]) => [y, x]),
          { color, weight: 7 },
        )
          .bindPopup(
            tip(
              "OSM / SUMO · без натурной проверки · " +
                seg.edge +
                " · " +
                seg.metres +
                " м · " +
                (seg.surface === "unknown"
                  ? "покрытие неизвестно"
                  : seg.surface) +
                " · " +
                seg.speed +
                " км/ч · " +
                signs.join(", "),
            ),
          )
          .addTo(g);
      });
    function tip(t: string) {
      let span = document.createElement("span");
      span.textContent = t;
      return span;
    }
    samples?.forEach(([t, id, lon, lat]) =>
      L.circleMarker([lat, lon], {
        radius: 3,
        weight: 0,
        fillColor: ["#006b62", "#e27529", "#6052ae", "#347ec7"][id % 4],
        fillOpacity: 0.78,
      })
        .bindTooltip(tip("ТС " + id + " · " + t + " с"))
        .addTo(g),
    );
    Object.keys(s.stops).forEach((k) => {
      let st = s.stops[k];
      if (!st.active) return;
      let i = pair?.indexOf(k) ?? -1;
      const dot = L.circleMarker(pt(k), {
        radius: i >= 0 ? 9 : 5,
        weight: 3,
        color: i >= 0 ? "#d56820" : "#257c76",
        fillColor: i >= 0 ? "#ffca65" : "white",
        fillOpacity: 1,
      }).addTo(g);
      dot.bindTooltip(
        tip((i === 0 ? "А · " : i === 1 ? "Б · " : "") + st.name),
        {
          permanent:
            i >= 0 ||
            (!pair &&
              [
                "Автостанция",
                "Каменская",
                "Склады (запад)",
                "Восток",
                "Почта",
              ].includes(st.name)),
          direction: "bottom",
          offset: [0, 6],
        },
      );
      dot.on("click", () => onPick?.(k));
    });
    if (!onPick)
      s.vehicles
        .filter((v) => !focus || v.id === focus)
        .forEach((v) => {
          let gps = v.gps_at && Date.now() - Date.parse(v.gps_at) < 300000;
          let marker = L.marker(gps ? [v.lat, v.lon] : pt(v.pos), {
            icon: L.divIcon({
              className: "vmark" + (!v.available ? " off" : ""),
              html:
                '<svg viewBox="0 0 24 24" fill="none" stroke="white" stroke-width="2"><rect x="4" y="3" width="16" height="16" rx="4"/><path d="M4 13H20M8 16h1M15 16h1M8 19v3M16 19v3"/></svg>' +
                v.id,
              iconSize: [40, 26],
              iconAnchor: [20, 33],
            }),
          }).addTo(g);
          marker.bindPopup(
            tip(
              v.name +
                " · " +
                v.load +
                "/" +
                v.capacity +
                " · " +
                (gps ? "GPS " : "Остановка ") +
                fmt(gps ? v.gps_at : v.updated, true),
            ),
          );
        });
    return () => {
      g.remove();
    };
  }, [
    JSON.stringify([s.stops, s.vehicles, routes, index, layer, pair, focus]),
    onPick,
  ]);
  return (
    <>
      {pair && (
        <>
          {s.role === "dispatcher" && (
            <label>
              Расчёт для транспорта
              <select value={vehicle} onChange={(e) => V(e.target.value)}>
                <option value="0">Легковой · 15 ₽/км · 250 ₽/ч</option>
                {s.vehicles.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name}
                  </option>
                ))}
              </select>
            </label>
          )}
          {routes.length > 0 && (
            <>
              <div className="paths">
                {routes.map((r, i) => (
                  <button
                    type="button"
                    key={i}
                    aria-pressed={i === index}
                    onClick={() => choose(i)}
                  >
                    <b>{i === 0 ? "Рекомендуемый" : "Вариант " + (i + 1)}</b>
                    <span>
                      {(r.metres / 1000).toFixed(2)} км ·{" "}
                      {Math.ceil(r.seconds / 60)} мин · {r.cost} ₽
                    </span>
                    <small>
                      {[r.fast && "Быстрый", r.short && "Короткий"]
                        .filter(Boolean)
                        .join(" · ") || "Объезд"}{" "}
                      · {r.cover}
                    </small>
                  </button>
                ))}
              </div>
              <select
                aria-label="Слой маршрута"
                value={layer}
                onChange={(e) => show(e.target.value)}
              >
                <option value="">Маршрут</option>
                <option value="rules">Ограничения и светофоры</option>
                <option value="surface">Покрытие</option>
              </select>
              {layer && (
                <small>
                  {layer === "surface"
                    ? "Зелёный — твёрдое, оранжевый — рыхлое, серый — нет данных. "
                    : "Красный — участки с ограничениями. "}
                  Нажмите на участок для подробностей.
                </small>
              )}
            </>
          )}
        </>
      )}
      <div className={"mapbox " + (wide ? "wide" : "")}>
        <div ref={ref} className="map" />
        <div className="tools">
          <button
            type="button"
            className="icon"
            title="Весь маршрут"
            onClick={fit}
          >
            <LocateFixed />
          </button>
          <button
            type="button"
            className="icon"
            title="Масштаб карты"
            onClick={() => set(!wide)}
          >
            {wide ? <Minimize2 /> : <Maximize2 />}
          </button>
        </div>
        {err && <div className="warning">{err}</div>}
      </div>
    </>
  );
}

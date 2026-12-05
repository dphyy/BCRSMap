import React, { useCallback, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ArrowDownUp,
  Bus,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Footprints,
  Info,
  Layers,
  LocateFixed,
  MapPin,
  Navigation,
  Recycle,
  RefreshCw,
  Search,
  Settings2,
  ShieldCheck,
  TrainFront,
  X,
  WifiOff,
  ExternalLink,
} from "lucide-react";
import { FamiliarRoutes } from "./FamiliarRoutes";
import JourneyMap from "./Map";
import {
  api,
  searchPlan,
  duration,
  initialDestination,
  initialOrigin,
  isFresh,
  time,
  type Input,
  type Machine,
  type Mode,
  type Option,
  type Plan,
  type Point,
  type Source,
} from "./types";
import "./style.css";

const icons = { mixed: Layers, rail: TrainFront, bus: Bus, walk: Footprints };
const modeNames: Record<Mode, string> = {
  mixed: "Mixed",
  rail: "MRT / LRT",
  bus: "Bus",
  walk: "Walk",
};
const legIcon = (mode: string) =>
  mode === "BUS"
    ? Bus
    : mode === "RAIL"
      ? TrainFront
      : mode === "RETURN"
        ? Recycle
        : Footprints;
function displayHour(minute: number) {
  return [Math.floor(minute / 60), minute % 60]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
}

function LocationField({
  label,
  point,
  onChange,
  source,
  onPin,
  onDraftChange,
}: {
  label: string;
  point: Point;
  onChange: (p: Point) => void;
  source: Source;
  onPin: () => void;
  onDraftChange: (dirty: boolean) => void;
}) {
  const [query, setQuery] = useState(point.name),
    [focused, setFocused] = useState(false),
    [matches, setMatches] = useState<{ query: string; places: Point[] } | null>(
      null,
    ),
    [message, setMessage] = useState("");
  const results = matches?.query === query ? matches.places : [];
  const field = useRef<HTMLDivElement>(null);
  useEffect(() => {
    setQuery(point.name);
    onDraftChange(false);
  }, [point, onDraftChange]);
  useEffect(() => {
    if (!focused || query === point.name || query.trim().length < 2) {
      setMatches(null);
      return;
    }
    const controller = new AbortController();
    const timer = setTimeout(() => {
      setMessage("Searching…");
      api<Point[]>(
        `/api/search?q=${encodeURIComponent(query)}&source=${source}`,
        { signal: controller.signal },
      )
        .then((r) => {
          setMatches({ query, places: r });
          setMessage(r.length ? "" : "No matching address. Try a postal code.");
        })
        .catch((e) => {
          if (e.name !== "AbortError") setMessage(e.message);
        });
    }, 400);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query, focused, source, point.name]);
  return (
    <div className="location-field" ref={field}>
      <span className={`endpoint-dot ${label === "From" ? "a" : "b"}`}>
        {label === "From" ? "A" : "B"}
      </span>
      <label>
        <span>{label}</span>
        <input
          aria-label={label}
          value={query}
          onFocus={() => setFocused(true)}
          onBlur={(e) => {
            if (!field.current?.contains(e.relatedTarget)) setFocused(false);
          }}
          onChange={(e) => {
            setQuery(e.target.value);
            setFocused(true);
            setMessage("");
            onDraftChange(e.target.value !== point.name);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") {
              e.preventDefault();
              field.current
                ?.querySelector<HTMLButtonElement>('[role="option"]')
                ?.focus();
            }
            if (e.key === "Escape") {
              setQuery(point.name);
              setFocused(false);
              onDraftChange(false);
            }
            if (e.key === "Enter" && results.length === 1) {
              e.preventDefault();
              onChange(results[0]);
              onDraftChange(false);
              setFocused(false);
            }
          }}
          placeholder="Search address or postal code"
          autoComplete="off"
        />
      </label>
      <button
        className="icon-button"
        title={`Choose ${label.toLowerCase()} on map`}
        aria-label={`Choose ${label.toLowerCase()} on map`}
        onClick={onPin}
      >
        <MapPin size={18} />
      </button>
      {focused && query !== point.name && query.length >= 2 && (
        <div
          className="search-results"
          role="listbox"
          aria-label={`${label} results`}
        >
          {results.map((p, i) => (
            <button
              key={`${p.lat}-${p.lng}-${i}`}
              role="option"
              aria-selected={false}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => {
                onChange(p);
                onDraftChange(false);
                setFocused(false);
              }}
            >
              <MapPin size={16} />
              <span>{p.name}</span>
            </button>
          ))}
          {message && <p>{message}</p>}
        </div>
      )}
    </div>
  );
}

function RouteModes({ option }: { option: Option }) {
  return (
    <div className="route-modes">
      {option.legs
        .filter((l) => l.mode !== "WALK" || l.distance > 40)
        .map((l, i) => {
          const Icon = legIcon(l.mode);
          return (
            <React.Fragment key={i}>
              {i > 0 && <ChevronRight size={12} />}
              <span className={l.mode === "RETURN" ? "return-mode" : ""}>
                <Icon size={16} />
                {l.mode === "RAIL" || l.mode === "BUS" ? (
                  <small>{l.line}</small>
                ) : null}
              </span>
            </React.Fragment>
          );
        })}
    </div>
  );
}

function App() {
  const [drafts, setDrafts] = useState({ origin: false, destination: false });
  const draftOrigin = useCallback(
    (dirty: boolean) => setDrafts((d) => ({ ...d, origin: dirty })),
    [],
  );
  const draftDestination = useCallback(
    (dirty: boolean) => setDrafts((d) => ({ ...d, destination: dirty })),
    [],
  );
  const helpDialog = useRef<HTMLDialogElement>(null);
  const [origin, setOrigin] = useState(initialOrigin),
    [destination, setDestination] = useState(initialDestination);
  const source = "live";
  const [nearest, setNearest] = useState(false),
    [mode, setMode] = useState<Mode>("mixed"),
    [returns, setReturns] = useState(true),
    [dwell, setDwell] = useState<Input["dwell"]>(null),
    [detours, setDetours] = useState<Input["detours"]>("transfers");
  const [editing, setEditing] = useState(true);
  const unavailable = useRef<Record<string, number>>({});
  useEffect(() => {
    try {
      unavailable.current =
        JSON.parse(localStorage.getItem("bcrsmap-unavailable") || "{}") || {};
    } catch {
      /* A local report also works within this session. */
    }
  }, []);
  const [plan, setPlan] = useState<Plan | null>(null),
    [preview, setPreview] = useState<Option | null>(null),
    [selected, setSelected] = useState<Option | null>(null),
    [machines, setMachines] = useState<Machine[]>([]),
    [loading, setLoading] = useState(false),
    [error, setError] = useState(""),
    [toast, setToast] = useState("");
  const [picking, setPicking] = useState<"origin" | "destination" | null>(null),
    [detail, setDetail] = useState(false),
    [machineDetail, setMachineDetail] = useState<Machine | null>(null),
    [help, setHelp] = useState(false),
    [clock, setClock] = useState(Date.now()),
    [online, setOnline] = useState(navigator.onLine),
    [config, setConfig] = useState({
      routingReady: false,
      machinesReady: false,
      machineSource: "feed",
    }),
    [excluded, setExcluded] = useState<string[]>([]);
  useEffect(() => {
    if (help) helpDialog.current?.showModal();
  }, [help]);
  const request = useRef<AbortController | null>(null),
    version = useRef(0),
    currentInput = useRef<Input | null>(null);
  const input: Input = {
    origin,
    destination,
    source,
    mode,
    returns,
    nearest,
    dwell,
    detours,
    excluded,
  };
  currentInput.current = input;
  const invalidate = () => {
    version.current++;
    request.current?.abort();
    setLoading(false);
    setPlan(null);
    setEditing(true);
    setMachineDetail(null);
    setMachines([]);
    setSelected(null);
    setDetail(false);
    setError("");
    setExcluded([]);
  };
  useEffect(() => {
    api<typeof config>("/api/config")
      .then(setConfig)
      .catch(() => setError("Start the Python backend to connect BCRSMap."));
  }, []);
  useEffect(() => {
    const tick = () => setClock(Date.now());
    const id = setInterval(tick, 15000);
    document.addEventListener("visibilitychange", tick);
    const changed = () => setOnline(navigator.onLine);
    window.addEventListener("online", changed);
    window.addEventListener("offline", changed);
    return () => {
      clearInterval(id);
      document.removeEventListener("visibilitychange", tick);
      window.removeEventListener("online", changed);
      window.removeEventListener("offline", changed);
    };
  }, []);
  useEffect(() => {
    if (!toast) return;
    const id = setTimeout(() => setToast(""), 5000);
    return () => clearTimeout(id);
  }, [toast]);
  useEffect(() => {
    const saved = (() => {
      try {
        return localStorage.getItem("bcrsmap-preferences");
      } catch {
        return null;
      }
    })();
    if (saved) {
      try {
        const p = JSON.parse(saved);
        if (["mixed", "rail", "bus", "walk"].includes(p.mode)) setMode(p.mode);
      } catch {
        /* Ignore invalid device-local settings. */
      }
    }
  }, []);

  async function search(overrides: Partial<Input> = {}) {
    if (!navigator.onLine) {
      setError(
        "You’re offline. Machine availability and live journeys cannot be checked.",
      );
      return;
    }
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    const sequence = ++version.current;
    setPreview(null);
    setLoading(true);
    setError("");
    setDetail(false);
    setMachineDetail(null);
    const payload = { ...currentInput.current!, ...overrides };
    if (payload.nearest) {
      setSelected(null);
      setMachines([]);
      setPlan(null);
    }
    const recentReports = Object.entries(unavailable.current)
      .filter(([, until]) => until > Date.now())
      .sort((a, b) => b[1] - a[1])
      .map(([id]) => id);
    payload.excluded = [
      ...new Set([...payload.excluded, ...recentReports]),
    ].slice(0, 30);
    try {
      localStorage.setItem(
        "bcrsmap-preferences",
        JSON.stringify({ mode: payload.mode }),
      );
    } catch {
      /* Device storage may be disabled. */
    }
    try {
      const result = await searchPlan(payload, controller.signal, (option) => {
        if (
          sequence !== version.current ||
          !option.machine ||
          !isFresh(option.machine, Date.now())
        )
          return;
        setClock(Date.now());
        setEditing(false);
        setPreview(option);
        setSelected(option);
        setMachines([option.machine]);
        setPlan(null);
      });
      if (sequence !== version.current) return;
      setPlan(result);
      setMachineDetail(null);
      setEditing(false);
      setSelected(result.options[0] || result.baseline);
      setMachines([
        ...result.machines,
        ...(result.nearbyDetails || []).map((d) => d.machine),
      ]);
      setClock(Date.now());
      if (overrides.excluded?.length)
        setToast(
          result.options.length
            ? "Found another return option."
            : "No other verified return option fits this journey.",
        );
    } catch (e) {
      if (
        sequence === version.current &&
        !(e instanceof DOMException && e.name === "AbortError")
      ) {
        setPlan(null);
        setPreview(null);
        setEditing(true);
        setSelected(null);
        setMachines([]);
        setError(
          e instanceof Error ? e.message : "Unable to plan this journey.",
        );
      }
    } finally {
      if (sequence === version.current) {
        setPreview(null);
        setLoading(false);
      }
    }
  }
  const choosePoint = (p: Point) => {
    if (p.lat < 1.15 || p.lat > 1.48 || p.lng < 103.59 || p.lng > 104.1) {
      setToast("Choose a point in Singapore.");
      return;
    }
    invalidate();
    if (picking === "origin") setOrigin(p);
    else setDestination(p);
    setPicking(null);
  };
  const locate = () => {
    if (!navigator.geolocation) {
      setError("Location is not supported on this device.");
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (p) => {
        if (
          p.coords.latitude < 1.15 ||
          p.coords.latitude > 1.48 ||
          p.coords.longitude < 103.59 ||
          p.coords.longitude > 104.1
        ) {
          setError(
            "Your location is outside Singapore. Search for a starting point instead.",
          );
          return;
        }
        invalidate();
        setOrigin({
          name: "Current location",
          lat: p.coords.latitude,
          lng: p.coords.longitude,
        });
      },
      () =>
        setError(
          "Location access was unavailable. You can search or place a pin instead.",
        ),
      { timeout: 10000 },
    );
  };
  useEffect(() => {
    if (picking && window.matchMedia("(max-width: 900px)").matches)
      document.querySelector(".map-panel")?.scrollIntoView({ block: "start" });
  }, [picking]);
  useEffect(() => {
    if (detail && window.matchMedia("(max-width: 900px)").matches)
      document
        .querySelector(".detail-panel")
        ?.scrollIntoView({ block: "start" });
  }, [detail, selected]);
  useEffect(() => {
    if (!nearest || !machines.length) return;
    const deadlines = machines
      .flatMap((m) =>
        [m.capacity, m.operating].flatMap((s) =>
          [s.fetchedAt, s.websiteCheckedAt, s.sourceUpdatedAt]
            .filter((t): t is number => t != null)
            .map((t) => t + 120001),
        ),
      )
      .filter((t) => t > clock);
    if (!deadlines.length) return;
    const id = setTimeout(
      () => setClock(Date.now()),
      Math.max(0, Math.min(...deadlines) - Date.now()),
    );
    return () => clearTimeout(id);
  }, [nearest, machines, clock]);
  const shownOptions = (plan?.options || []).filter(
    (o) => !nearest || (o.machine && online && isFresh(o.machine, clock)),
  );
  const nearbyDetails = (plan?.nearbyDetails || []).filter(
    (d) => online && isFresh(d.machine, clock),
  );
  const expiredNearest =
    nearest && !!plan && !shownOptions.length && !nearbyDetails.length;
  useEffect(() => {
    if (
      nearest &&
      selected?.machine &&
      (!online || !isFresh(selected.machine, clock))
    ) {
      setSelected(null);
      setDetail(false);
      setMachineDetail(null);
    }
  }, [nearest, selected, clock, online]);
  const selectedFresh = !selected?.machine || isFresh(selected.machine, clock);
  const addedMinutes = (option: Option) =>
    plan?.baseline
      ? duration(option) - duration(plan.baseline)
      : option.extraMinutes;
  const routeCard = (o: Option, index: number) => (
    <button
      key={o.id}
      className={`route-card ${selected?.id === o.id ? "selected" : ""}`}
      onClick={() => {
        setSelected(o);
        setDetail(true);
        setMachineDetail(null);
      }}
    >
      <div className="card-top">
        <span className="eyebrow">
          {o.machine && (!isFresh(o.machine, clock) || !online)
            ? "REFRESH STATUS"
            : index === 0
              ? "BEST MATCH"
              : "ALTERNATIVE"}
        </span>
        <span className="extra">
          {nearest
            ? Math.round(o.legs.reduce((n, l) => n + l.distance, 0)) + " m"
            : "+" + addedMinutes(o) + " min"}
        </span>
      </div>
      <div className="card-title">
        <strong>
          {duration(o)} <span>min</span>
        </strong>
        <span>
          {o.reason}
          {!nearest &&
            o.legs.some((l) => l.mode === "RETURN") &&
            ` · ${Math.round((o.legs.find((l) => l.mode === "RETURN")!.departure - o.departure) / 60000)} min to return`}
        </span>
      </div>
      <RouteModes option={o} />
      <div className="machine-line">
        <Recycle size={16} />
        <span>{o.machine?.name}</span>
      </div>
      <div className="card-meta">
        <span>
          <Footprints size={14} />
          {Math.ceil(o.walkMinutes)} min walk
        </span>
        <span>
          {nearest
            ? ""
            : o.extraBoardings
              ? `${o.extraBoardings} extra boarding${o.extraBoardings > 1 ? "s" : ""}`
              : "No extra boarding"}
        </span>
      </div>
      <div
        className={`availability ${o.machine && isFresh(o.machine, clock) && online ? "" : "stale"}`}
      >
        <span />
        {o.machine && isFresh(o.machine, clock) && online
          ? o.machine.capacity.basis === "website"
            ? "Website reports In Operation"
            : "Reported available"
          : "Status needs refreshing"}
        {o.machine?.hours === "unlisted" && " · Opening hours unlisted"}
        <ChevronRight size={16} />
      </div>
    </button>
  );

  return (
    <div className={`app-shell ${plan && !editing ? "showing-results" : ""}`}>
      <header className="app-header">
        <a className="brand" href="/" aria-label="BCRSMap home">
          <span className="brand-icon">
            <Recycle size={24} />
          </span>
          <span>
            BCRS<span className="brand-light">Map</span>
          </span>
          <span className="country">Singapore</span>
        </a>
        <nav>
          <button onClick={() => setHelp(true)}>How it works</button>
        </nav>
      </header>
      <div className={`source-banner ${source === "live" ? "live" : ""}`}>
        <Info size={15} />
        <span>
          {!config.routingReady
            ? "Live routing requires OneMap credentials."
            : "Live routes from OneMap · Machine status from Return Right"}
        </span>
        {!online && (
          <strong>
            <WifiOff size={14} /> Offline
          </strong>
        )}
      </div>
      <main className="workspace">
        <aside className="planner-panel">
          <div className="intro">
            <h1 className="visually-hidden">
              {nearest ? "Find a return machine" : "Plan your journey"}
            </h1>
            <div className="task-switch" aria-label="Planner">
              {["Plan a journey", "Nearest machine"].map((label, i) => (
                <button
                  key={label}
                  aria-pressed={nearest === Boolean(i)}
                  onClick={() => {
                    invalidate();
                    setPicking(null);
                    setNearest(Boolean(i));
                  }}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
          {plan && !editing && (
            <button className="edit-journey" onClick={() => setEditing(true)}>
              <span>
                <strong>{origin.name}</strong>
                {!nearest && <small>To {destination.name}</small>}
              </span>
              <b>Edit search</b>
            </button>
          )}
          {editing && (
            <section className="journey-form" aria-label="Plan your journey">
              <div className="locations">
                <LocationField
                  onDraftChange={draftOrigin}
                  label="From"
                  point={origin}
                  source={source}
                  onChange={(p) => {
                    invalidate();
                    setOrigin(p);
                  }}
                  onPin={() => setPicking("origin")}
                />
                {!nearest && (
                  <>
                    <div className="location-divider" />
                    <LocationField
                      onDraftChange={draftDestination}
                      label="To"
                      point={destination}
                      source={source}
                      onChange={(p) => {
                        invalidate();
                        setDestination(p);
                      }}
                      onPin={() => setPicking("destination")}
                    />
                    <button
                      className="swap"
                      title="Swap locations"
                      aria-label="Swap locations"
                      onClick={() => {
                        invalidate();
                        setOrigin(destination);
                        setDestination(origin);
                      }}
                    >
                      <ArrowDownUp size={16} />
                    </button>
                  </>
                )}
              </div>
              <button className="location-shortcut" onClick={locate}>
                <LocateFixed size={14} /> Use my current location
              </button>
              {!nearest && (
                <>
                  <div
                    className="mode-switch"
                    aria-label="Transport preference"
                  >
                    {(Object.keys(modeNames) as Mode[]).map((m) => {
                      const Icon = icons[m];
                      return (
                        <button
                          key={m}
                          aria-pressed={mode === m}
                          className={mode === m ? "active" : ""}
                          onClick={() => {
                            invalidate();
                            setMode(m);
                          }}
                        >
                          <Icon size={19} />
                          <span>{modeNames[m]}</span>
                        </button>
                      );
                    })}
                  </div>
                  <button
                    className={`return-toggle ${returns ? "enabled" : ""}`}
                    role="switch"
                    aria-checked={returns}
                    onClick={() => {
                      invalidate();
                      setReturns(!returns);
                    }}
                  >
                    <span className="return-icon">
                      <Recycle size={24} />
                    </span>
                    <span>
                      <strong>Return containers</strong>
                    </span>
                    <span className="toggle-track">
                      <i />
                    </span>
                  </button>
                  {returns && (
                    <div className="preferences">
                      <details>
                        <summary>
                          <Settings2 size={15} /> Options
                          <ChevronDown size={15} />
                        </summary>
                        <label>
                          <span>Transit interruptions</span>
                          <div className="select-wrap">
                            <select
                              aria-label="Transit interruptions"
                              value={detours}
                              onChange={(e) => {
                                invalidate();
                                setDetours(e.target.value as Input["detours"]);
                              }}
                            >
                              <option value="transfers">
                                Include existing MRT–bus transfers
                              </option>
                              <option value="endpoints">
                                Before or after transit only
                              </option>
                              <option value="rail">Allow rail stopovers</option>
                              <option value="any">
                                Allow bus and rail stopovers
                              </option>
                            </select>
                            <ChevronDown size={16} />
                          </div>
                        </label>
                        <label>
                          <span>Time to return containers</span>
                          <div className="select-wrap">
                            <select
                              aria-label="Return time allowance"
                              value={dwell ?? ""}
                              onChange={(e) => {
                                invalidate();
                                setDwell(
                                  e.target.value
                                    ? Number(e.target.value)
                                    : null,
                                );
                              }}
                            >
                              <option value="">N/A · Fastest journey</option>
                              {[2, 3, 5, 10].map((n) => (
                                <option value={n} key={n}>
                                  {n} minutes
                                </option>
                              ))}
                            </select>
                            <ChevronDown size={16} />
                          </div>
                        </label>
                        <p>
                          {dwell === null
                            ? "Allow 2 minutes at the machine and show the earliest arrival first."
                            : "Walking and onward waiting are included. Extra bus boardings lower a route’s ranking."}
                        </p>
                      </details>
                    </div>
                  )}
                </>
              )}
              <button
                className="primary-button find-button"
                onClick={() => search()}
                disabled={
                  loading ||
                  !online ||
                  drafts.origin ||
                  (!nearest && drafts.destination)
                }
              >
                {loading ? (
                  <RefreshCw size={18} className="spin" />
                ) : (
                  <Search size={18} />
                )}{" "}
                {loading
                  ? "Finding routes…"
                  : nearest
                    ? "Find nearest machine"
                    : "Find my route"}
              </button>
              {(drafts.origin || (!nearest && drafts.destination)) && (
                <p className="result-note">
                  Select a search result or place a map pin before planning.
                </p>
              )}
              <div className="departure-note">
                <Clock3 size={13} /> Leaving now · Singapore time
              </div>
            </section>
          )}
          {!nearest && editing && (
            <FamiliarRoutes
              origin={origin}
              destination={destination}
              dirty={drafts.origin || drafts.destination}
              onChoose={(a, b) => {
                invalidate();
                setOrigin(a);
                setDestination(b);
                search({ origin: a, destination: b, excluded: [] });
              }}
            />
          )}
          {error && (
            <div className="error" role="alert">
              <Info size={18} />
              <span>
                {error}
                {nearest && online && (
                  <>
                    {" "}
                    <a
                      href="https://returnright.sg/p/find-my-nearest-rvm"
                      target="_blank"
                      rel="noreferrer"
                    >
                      Open the official machine finder
                    </a>
                  </>
                )}
              </span>
            </div>
          )}
          <section className="results" aria-live="polite">
            {loading ? (
              <div className="loading-state">
                {preview?.machine &&
                  online &&
                  isFresh(preview.machine, clock) && (
                    <div className="machine-line" role="status">
                      <Recycle size={16} />
                      <span>
                        <strong>{preview.machine.name}</strong>
                        <br />
                        {preview.machine.address}
                        <br />
                        {duration(preview)} min {nearest ? "walk" : "journey"} ·
                        Comparing alternatives…
                      </span>
                    </div>
                  )}
                <div className="skeleton" />
                <div className="skeleton short" />
                <p>
                  Checking the journey, return points and onward connections.
                </p>
              </div>
            ) : plan ? (
              <>
                <div className="results-heading">
                  <h2>
                    {nearest
                      ? "Nearby machines"
                      : returns
                        ? "Your return options"
                        : "Your journey"}
                  </h2>
                  <span>
                    {nearest && nearbyDetails.length
                      ? `${shownOptions.length} routed`
                      : shownOptions.length
                        ? `${shownOptions.length} found`
                        : returns
                          ? "No match"
                          : "Ready"}
                  </span>
                </div>
                {(nearest || returns) && shownOptions.map(routeCard)}
                {nearest && nearbyDetails.length > 0 && (
                  <section aria-label="Other nearby machines">
                    <h3>Other nearby machines</h3>
                    {nearbyDetails.map(({ machine, reason }) => (
                      <article className="route-card" key={machine.id}>
                        <strong>{machine.name}</strong>
                        <div>{machine.address}</div>
                        <p>
                          {machine.statusLabel || "Reported available"} ·{" "}
                          {reason === "outside_hours"
                            ? "Closed at the estimated return time"
                            : reason === "hours_unknown"
                              ? "Access hours could not be confirmed"
                              : "Walking directions unavailable"}
                        </p>
                        {reason === "outside_hours" &&
                          typeof machine.hours === "object" &&
                          "open" in machine.hours &&
                          machine.hours.open !== machine.hours.close && (
                            <small>
                              Daily access {displayHour(machine.hours.open)}–
                              {displayHour(machine.hours.close)} SGT
                            </small>
                          )}
                      </article>
                    ))}
                  </section>
                )}
                {expiredNearest && (
                  <div className="empty-state">
                    <p>Machine status needs a fresh check.</p>
                    <button
                      className="primary-button"
                      disabled={!online || loading}
                      onClick={() => search()}
                    >
                      Check machines again
                    </button>
                  </div>
                )}
                {!nearest && returns && !plan.options.length && (
                  <div className="empty-state">
                    <Recycle size={26} />
                    <h3>
                      {plan.availabilityError
                        ? "Availability could not be checked"
                        : "No suitable return stop"}
                    </h3>
                    <p>
                      {plan.availabilityError
                        ? "Your ordinary route is below. Try refreshing when the machine-status source is available."
                        : !config.machinesReady
                          ? "Your ordinary route is below. A verified machine-status feed is needed before we can recommend a return."
                          : "We couldn’t verify a complete journey through a return point. See the checks below for details."}
                    </p>
                  </div>
                )}
                {!nearest && plan.baseline && (
                  <button
                    className={`baseline-card ${selected?.id === "baseline" ? "selected" : ""}`}
                    onClick={() => {
                      setSelected(plan.baseline);
                      setDetail(true);
                    }}
                  >
                    <div>
                      <span>
                        {returns ? "WITHOUT A RETURN" : "ORDINARY ROUTE"}
                      </span>
                      <strong>{duration(plan.baseline)} min</strong>
                    </div>
                    <RouteModes option={plan.baseline} />
                    <ChevronRight size={18} />
                  </button>
                )}
                {plan.notices.map((n, i) => (
                  <p className="result-note" key={i}>
                    {n}
                  </p>
                ))}
                {Object.keys(plan.rejected).length > 0 && (
                  <details className="rejected">
                    <summary>Why some options were excluded</summary>
                    {Object.entries(plan.rejected).map(([reason, count]) => (
                      <p key={reason}>
                        {reason} <b>{count}</b>
                      </p>
                    ))}
                  </details>
                )}
              </>
            ) : null}
          </section>
          <footer className="panel-footer">
            Independent project · Not affiliated with BCRS.
          </footer>
        </aside>
        <section className="map-panel" aria-label="Journey map">
          <div className="map-canvas">
            <JourneyMap
              origin={origin}
              destination={nearest ? (selected?.machine ?? null) : destination}
              machines={
                nearest
                  ? (plan?.machines ?? machines).filter(
                      (m) => online && isFresh(m, clock),
                    )
                  : machines
              }
              clock={clock}
              online={online}
              selected={selected}
              baseline={nearest ? undefined : (plan?.baseline ?? undefined)}
              picking={picking}
              onPick={choosePoint}
              onMachine={(m) => {
                setMachineDetail(m);
                setDetail(false);
              }}
            />
            {picking && (
              <div className="map-prompt">
                <MapPin size={18} />
                Tap the map to choose your{" "}
                {picking === "origin" ? "start" : "destination"}
                <button
                  aria-label="Cancel pin selection"
                  onClick={() => setPicking(null)}
                >
                  <X size={18} />
                </button>
              </div>
            )}
            <div className="map-legend">
              <span>
                <i className="legend-available" />
                {"Reported available"}
              </span>
              <span>
                <i className="legend-full" />
                Unavailable
              </span>
              <span className="legend-route">— Journey</span>
            </div>
          </div>
          {detail && selected && (
            <div className="detail-panel">
              <div className="detail-header">
                <button
                  className="icon-button"
                  onClick={() => setDetail(false)}
                  aria-label="Close journey details"
                >
                  <ChevronLeft size={20} />
                </button>
                <span>YOUR JOURNEY</span>
                <button
                  className="icon-button"
                  onClick={() => search()}
                  disabled={loading}
                  aria-label="Refresh journey"
                >
                  <RefreshCw size={17} className={loading ? "spin" : ""} />
                </button>
              </div>
              <div className="detail-summary">
                <h2>
                  {duration(selected)} <span>minutes</span>
                </h2>
                <p>
                  {time(selected.departure)} – {time(selected.arrival)}
                </p>
                <span className="reason-pill">{selected.reason}</span>
                {!nearest && selected.machine && (
                  <p className="detail-extra">
                    +{addedMinutes(selected)} min compared with your ordinary
                    route
                  </p>
                )}
              </div>
              {selected.machine && (
                <div className={`status-card ${!selectedFresh ? "stale" : ""}`}>
                  <ShieldCheck size={20} />
                  <div>
                    <strong>
                      {selectedFresh && online
                        ? selected.machine.capacity.basis === "website"
                          ? "Website reports In Operation"
                          : "Reported available"
                        : "Refresh before you go"}
                    </strong>
                    <p>
                      {selected.machine.hours === "unlisted" &&
                        "Opening hours unlisted. "}
                      {`Checked ${Math.max(0, Math.floor((clock - selected.machine.capacity.fetchedAt) / 60000))} min ago. Refresh before you leave.`}
                    </p>
                  </div>
                </div>
              )}
              <ol className="timeline">
                {selected.legs.map((leg, i) => {
                  if (
                    leg.mode === "WALK" &&
                    leg.distance === 0 &&
                    leg.arrival === leg.departure
                  )
                    return null;
                  const Icon = legIcon(leg.mode);
                  const previous = i
                    ? selected.legs[i - 1].arrival
                    : selected.departure;
                  return (
                    <li
                      key={i}
                      className={leg.mode === "RETURN" ? "return-step" : ""}
                    >
                      <span className="timeline-icon">
                        <Icon size={18} />
                      </span>
                      <div>
                        {leg.departure - previous > 30000 && (
                          <p className="wait-note">
                            {Math.ceil((leg.departure - previous) / 60000)} min
                            wait / connection
                          </p>
                        )}
                        <span className="step-time">{time(leg.departure)}</span>
                        <strong>{leg.instruction}</strong>
                        <p>
                          {Math.max(
                            1,
                            Math.ceil((leg.arrival - leg.departure) / 60000),
                          )}{" "}
                          min
                          {leg.mode === "WALK"
                            ? ` · ${Math.round(leg.distance)} m`
                            : ""}
                        </p>
                        {leg.mode === "RETURN" && selected.machine && (
                          <small>{selected.machine.access}</small>
                        )}
                      </div>
                    </li>
                  );
                })}
                <li>
                  <span className="timeline-icon finish">
                    <MapPin size={18} />
                  </span>
                  <div>
                    <span className="step-time">{time(selected.arrival)}</span>
                    <strong>
                      Arrive at{" "}
                      {nearest ? selected.machine?.name : destination.name}
                    </strong>
                    {nearest && selected.machine && (
                      <>
                        <p>{selected.machine.address}</p>
                        <small>{selected.machine.access}</small>
                      </>
                    )}
                  </div>
                </li>
              </ol>
              {selected.machine && (
                <div className="journey-actions">
                  <button
                    className="primary-button"
                    onClick={() => {
                      setToast(
                        "Return noted for this session. Continue with the onward journey.",
                      );
                    }}
                  >
                    <CheckCircle2 size={18} /> I’ve returned my containers
                  </button>
                  <button
                    className="secondary-button"
                    disabled={loading}
                    onClick={() => {
                      const id = selected.machine!.id;
                      unavailable.current = Object.fromEntries(
                        Object.entries(unavailable.current).filter(
                          ([, until]) => until > Date.now(),
                        ),
                      );
                      unavailable.current[id] = Date.now() + 30 * 60000;
                      try {
                        localStorage.setItem(
                          "bcrsmap-unavailable",
                          JSON.stringify(unavailable.current),
                        );
                      } catch {
                        /* Session still remembers the report. */
                      }
                      const ids = [...new Set([...excluded, id])].slice(-30);
                      setExcluded(ids);
                      search({ excluded: ids });
                    }}
                  >
                    Skip unavailable machine for 30 min
                  </button>
                </div>
              )}
              <p className="detail-disclaimer">
                {
                  "Follow signs and actual station access. Times are estimates; check availability again before departure."
                }
              </p>
            </div>
          )}
          {machineDetail && (
            <div className="machine-popup">
              <button
                className="close-popup icon-button"
                onClick={() => setMachineDetail(null)}
                aria-label="Close machine details"
              >
                <X size={18} />
              </button>
              <span className="eyebrow">{"RETURN POINT"}</span>
              <h3>{machineDetail.name}</h3>
              <p>{machineDetail.address}</p>
              {machineDetail.capacity.fillPercent != null && (
                <div
                  className={`capacity-bar ${machineDetail.capacity.status !== "available" ? "full" : ""}`}
                >
                  <i
                    style={{
                      width: `${machineDetail.capacity.fillPercent || 0}%`,
                    }}
                  />
                </div>
              )}
              <strong>
                {isFresh(machineDetail, clock) && online
                  ? machineDetail.statusLabel ||
                    machineDetail.capacity.status.replaceAll("_", " ")
                  : "Status needs refreshing"}
                {machineDetail.capacity.fillPercent != null
                  ? ` · last reported ${machineDetail.capacity.fillPercent}% full`
                  : ""}
              </strong>
              <p>{machineDetail.access}</p>
              {machineDetail.hours === "unlisted" && (
                <p>Opening hours unlisted.</p>
              )}
              {machineDetail.locationBasis === "address" && (
                <p>
                  Address-based map position; follow the access notes to locate
                  the machine.
                </p>
              )}
              <a
                href="https://returnright.sg/p/find-my-nearest-rvm"
                target="_blank"
                rel="noreferrer"
              >
                Check the official machine finder <ExternalLink size={14} />
              </a>
            </div>
          )}
        </section>
      </main>
      {toast && (
        <div className="toast" role="status">
          <CheckCircle2 size={18} />
          {toast}
        </div>
      )}
      {help && (
        <dialog
          ref={helpDialog}
          className="modal-backdrop"
          onCancel={() => setHelp(false)}
          onClick={(e) => {
            if (e.target === e.currentTarget) setHelp(false);
          }}
        >
          <section
            className="help-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="help-title"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              className="close-popup icon-button"
              autoFocus
              aria-label="Close help"
              onClick={() => setHelp(false)}
            >
              <X size={20} />
            </button>
            <span className="brand-icon">
              <Recycle size={25} />
            </span>
            <h2 id="help-title">A useful stop, not a separate trip.</h2>
            <p>
              Choose where you’re going and whether you have eligible containers
              to return. BCRSMap compares the ordinary journey with a return
              along the way.
            </p>
            <div>
              <ShieldCheck />
              <section>
                <h3>Fresh observations, honest limits</h3>
                <p>
                  Full, filling-fast, faulty, stale or unknown machines don’t
                  qualify. Reported availability can still change before you
                  arrive.
                </p>
              </section>
            </div>
            <div>
              <TrainFront />
              <section>
                <h3>Your transport preferences matter</h3>
                <p>
                  Look for returns near your endpoints or an existing MRT–bus
                  transfer. Rail stopovers are optional; bus interruptions carry
                  a larger inconvenience penalty.
                </p>
              </section>
            </div>
            <div>
              <Navigation />
              <section>
                <h3>Machine status</h3>
                <p>
                  BCRSMap reads the official finder’s labels. In Operation means
                  accepting containers; Filling Fast and Bin Full are excluded.
                  The latest website label is used as the current status, with
                  its check time shown. Cached labels expire after two minutes.
                </p>
              </section>
            </div>
            <a
              className="secondary-button"
              href="https://returnright.sg/faq"
              target="_blank"
              rel="noreferrer"
            >
              Container eligibility and scheme information{" "}
              <ExternalLink size={15} />
            </a>
          </section>
        </dialog>
      )}
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
if ("serviceWorker" in navigator && import.meta.env.PROD)
  navigator.serviceWorker.register("/sw.js").catch(() => {});

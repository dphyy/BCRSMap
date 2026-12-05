import { useState } from "react";
import { ChevronRight, MapPin, Trash2 } from "lucide-react";
import type { Point } from "./types";
import { initialOrigin, initialDestination } from "./types";

type Saved = { title: string; a: Point; b: Point };
const defaults: Saved[] = [
  { title: "Orchard to Raffles", a: initialOrigin, b: initialDestination },
  {
    title: "Tiong Bahru to City Hall",
    a: { name: "Tiong Bahru MRT", lat: 1.2865, lng: 103.827 },
    b: { name: "City Hall MRT", lat: 1.2929, lng: 103.8526 },
  },
  {
    title: "Tampines to Expo",
    a: { name: "Tampines MRT", lat: 1.3545, lng: 103.9453 },
    b: { name: "Expo MRT", lat: 1.335, lng: 103.9635 },
  },
];
const storageKey = "bcrsmap-familiar-routes";
function validPoint(p: Point) {
  return (
    p &&
    typeof p.name === "string" &&
    Number.isFinite(p.lat) &&
    Number.isFinite(p.lng)
  );
}
export function FamiliarRoutes({
  origin,
  destination,
  dirty,
  onChoose,
}: {
  origin: Point;
  destination: Point;
  dirty: boolean;
  onChoose: (a: Point, b: Point) => void;
}) {
  const [saved, setSaved] = useState<Saved[]>(() => {
    try {
      const raw = JSON.parse(localStorage.getItem(storageKey) ?? "null");
      if (Array.isArray(raw))
        return raw.filter(
          (r) =>
            r &&
            typeof r.title === "string" &&
            validPoint(r.a) &&
            validPoint(r.b),
        );
    } catch {
      /* Start with familiar Singapore journeys. */
    }
    return defaults;
  });
  const [title, setTitle] = useState("");
  const [notice, setNotice] = useState("");
  function persist(next: Saved[]) {
    setSaved(next);
    try {
      localStorage.setItem(storageKey, JSON.stringify(next));
      setNotice("");
    } catch {
      setNotice("Saved for this session. Device storage is unavailable.");
    }
  }
  return (
    <details className="familiar">
      <summary>Familiar routes</summary>
      {saved.map((r) => (
        <div className="saved-row" key={r.title}>
          <button onClick={() => onChoose(r.a, r.b)}>
            <MapPin size={15} />
            {r.title}
            <ChevronRight size={14} />
          </button>
          <button
            aria-label={`Remove ${r.title}`}
            onClick={() => persist(saved.filter((x) => x.title !== r.title))}
          >
            <Trash2 size={15} />
          </button>
        </div>
      ))}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (dirty || !title.trim()) return;
          persist([
            ...saved.filter((r) => r.title !== title.trim()),
            { title: title.trim(), a: origin, b: destination },
          ]);
          setTitle("");
        }}
      >
        <label>
          Save these locations as
          <input
            value={title}
            maxLength={80}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="e.g. Home to work"
          />
        </label>
        <button disabled={dirty || !title.trim()}>
          {saved.some((r) => r.title === title.trim())
            ? "Update route"
            : "Save route"}
        </button>
      </form>
      {notice && <small role="status">{notice}</small>}
    </details>
  );
}

import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { isFresh, type Machine, type Option, type Point } from "./types";

type Props = {
  clock: number;
  online: boolean;
  origin: Point;
  destination: Point;
  machines: Machine[];
  selected: Option | null;
  baseline?: Option;
  picking: "origin" | "destination" | null;
  onPick: (p: Point) => void;
  onMachine: (m: Machine) => void;
};
export default function JourneyMap(props: Props) {
  const host = useRef<HTMLDivElement>(null),
    map = useRef<L.Map | null>(null),
    layer = useRef<L.LayerGroup | null>(null);
  const lastBounds = useRef("");
  const latest = useRef(props);
  latest.current = props;
  useEffect(() => {
    if (!host.current) return;
    const instance = L.map(host.current, {
      zoomControl: false,
      minZoom: 10,
      maxZoom: 19,
    }).setView([1.296, 103.843], 14);
    L.tileLayer(
      "https://www.onemap.gov.sg/maps/tiles/Default/{z}/{x}/{y}.png",
      {
        attribution:
          '<a href="https://www.onemap.gov.sg/">OneMap</a> © contributors | Singapore Land Authority',
        maxZoom: 19,
      },
    ).addTo(instance);
    L.control.zoom({ position: "bottomright" }).addTo(instance);
    const group = L.layerGroup().addTo(instance);
    map.current = instance;
    layer.current = group;
    instance.on("click", (event: L.LeafletMouseEvent) => {
      if (latest.current.picking)
        latest.current.onPick({
          lat: event.latlng.lat,
          lng: event.latlng.lng,
          name: `Map pin · ${event.latlng.lat.toFixed(4)}, ${event.latlng.lng.toFixed(4)}`,
        });
    });
    const resize = new ResizeObserver(() => instance.invalidateSize());
    resize.observe(host.current);
    return () => {
      resize.disconnect();
      instance.remove();
      map.current = null;
    };
  }, []);
  useEffect(() => {
    const instance = map.current,
      group = layer.current;
    if (!instance || !group) return;
    group.clearLayers();
    const pin = (p: Point, label: string, kind: string) =>
      L.marker([p.lat, p.lng], {
        icon: L.divIcon({
          className: `map-pin ${kind}`,
          html: `<span>${label}</span>`,
          iconSize: [34, 34],
          iconAnchor: [17, 34],
        }),
        title: p.name,
      }).addTo(group);
    if (props.baseline && props.selected?.id !== "baseline")
      props.baseline.legs.forEach((l) =>
        L.polyline(l.path, {
          color: "#8a9f98",
          weight: 5,
          opacity: 0.45,
          dashArray: "5 8",
        }).addTo(group),
      );
    props.selected?.legs.forEach((l) => {
      if (l.path.length > 1)
        L.polyline(l.path, {
          color: l.mode === "WALK" ? "#377c6a" : "#174d3e",
          weight: l.mode === "WALK" ? 4 : 6,
          opacity: 0.95,
          dashArray: l.mode === "WALK" ? "3 9" : undefined,
        }).addTo(group);
    });
    props.machines.forEach((m) => {
      const full =
        !props.online ||
        !isFresh(m, props.clock) ||
        m.capacity.status !== "available" ||
        m.operating.status !== "available" ||
        (m.capacity.fillPercent ?? 0) >= 70;
      const marker = pin(
        m,
        "♲",
        full
          ? "unavailable"
          : props.selected?.machine?.id === m.id
            ? "chosen"
            : "available",
      );
      const tip = document.createElement("span");
      tip.textContent = m.name;
      marker.bindTooltip(tip, { direction: "top" });
      marker.on("click", () => latest.current.onMachine(m));
    });
    pin(props.origin, "A", "origin");
    pin(props.destination, "B", "destination");
    const points: [number, number][] = [
      [props.origin.lat, props.origin.lng],
      [props.destination.lat, props.destination.lng],
    ];
    props.selected?.legs.forEach((l) => points.push(...l.path));
    const boundsKey = JSON.stringify(points);
    if (lastBounds.current !== boundsKey) {
      instance.fitBounds(L.latLngBounds(points), {
        padding: [70, 70],
        maxZoom: 15,
        animate: false,
      });
      lastBounds.current = boundsKey;
    }
  }, [
    props.origin,
    props.destination,
    props.machines,
    props.selected,
    props.baseline,
    props.clock,
    props.online,
  ]);
  return (
    <div
      ref={host}
      className={`journey-map ${props.picking ? "picking" : ""}`}
      aria-label="Singapore journey map. Use the location search fields as an alternative to selecting map pins."
    />
  );
}

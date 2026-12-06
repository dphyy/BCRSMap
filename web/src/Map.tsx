import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { isFresh, type Machine, type Option, type Point } from "./types";

function railColour(line: string | undefined, instruction: string) {
  const colours: [RegExp, string][] = [
    [/^(NS|NSL)$|NORTH SOUTH LINE/, "#d42e12"],
    [/^(CC|CCL|CE)$|CIRCLE LINE/, "#e99617"],
    [/^(EW|EWL|CG)$|EAST WEST LINE/, "#009645"],
    [/^(NE|NEL)$|NORTH EAST LINE/, "#9900aa"],
    [/^(DT|DTL)$|DOWNTOWN LINE/, "#005ec4"],
    [/^(TE|TEL)$|THOMSON EAST COAST LINE/, "#9d5b25"],
    [/^(BP|PE|PW|SE|SW)$|LRT/, "#708472"],
  ];
  return (
    colours.find(
      ([pattern]) =>
        pattern.test((line || "").toUpperCase()) ||
        pattern.test(instruction.toUpperCase().replaceAll("-", " ")),
    )?.[1] ?? "#586678"
  );
}

type Props = {
  clock: number;
  online: boolean;
  origin: Point;
  destination: Point | null;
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
          '<img src="https://www.onemap.gov.sg/web-assets/images/logo/om_logo.png" width="20" height="20" alt="" /> <a href="https://www.onemap.gov.sg/" target="_blank" rel="noopener noreferrer">OneMap</a> © contributors | <a href="https://www.sla.gov.sg/" target="_blank" rel="noopener noreferrer">Singapore Land Authority</a>',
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
    props.selected?.legs.forEach((leg) => {
      if (leg.path.length < 2) return;
      const rail = railColour(leg.line, leg.instruction);
      const route = L.polyline(leg.path, {
        color:
          leg.mode === "RAIL"
            ? rail
            : leg.mode === "BUS"
              ? "#215d99"
              : "#44534f",
        weight: leg.mode === "WALK" ? 4 : 6,
        opacity: 0.95,
        dashArray: leg.mode === "WALK" ? "3 8" : undefined,
      }).addTo(group);
      if ((leg.mode === "BUS" || leg.mode === "RAIL") && leg.line) {
        const label = document.createElement("span");
        label.className = "line-badge";
        label.textContent = leg.mode === "BUS" ? `Bus ${leg.line}` : leg.line;
        label.style.borderColor = leg.mode === "BUS" ? "#215d99" : rail;
        L.marker(route.getCenter(), {
          interactive: false,
          keyboard: false,
          icon: L.divIcon({
            className: "line-label",
            html: label,
            iconSize: [0, 0],
          }),
        }).addTo(group);
      }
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
    if (props.destination && props.destination !== props.selected?.machine)
      pin(props.destination, "B", "destination");
    const points: [number, number][] = [[props.origin.lat, props.origin.lng]];
    if (props.destination)
      points.push([props.destination.lat, props.destination.lng]);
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

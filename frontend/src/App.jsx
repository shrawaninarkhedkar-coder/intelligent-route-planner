import { useCallback, useEffect, useMemo, useState } from "react";
import { CircleMarker, MapContainer, Polyline, TileLayer, Tooltip } from "react-leaflet";
import {
  AlertTriangle,
  ArrowLeftRight,
  Clock,
  DollarSign,
  GitBranch,
  Leaf,
  Navigation,
  Route,
  Sliders,
  TrafficCone
} from "lucide-react";

const API_BASE = import.meta.env.VITE_API_BASE || "";

const OBJECTIVES = [
  { id: "time", label: "Fastest", icon: Clock },
  { id: "distance", label: "Shortest", icon: Route },
  { id: "money", label: "Lowest Toll", icon: DollarSign },
  { id: "eco", label: "Eco-Friendly", icon: Leaf },
  { id: "weighted", label: "Weighted", icon: Sliders }
];

function edgeKey(u, v) {
  return `${u}->${v}`;
}

export default function App() {
  const [graph, setGraph] = useState({ nodes: [], edges: [] });
  const [src, setSrc] = useState("N0_0");
  const [dst, setDst] = useState("N4_4");
  const [objective, setObjective] = useState("time");
  const [algorithm, setAlgorithm] = useState("auto");

  // Weighted multi-criteria weights
  const [alpha, setAlpha] = useState(1.0);
  const [beta, setBeta] = useState(0.2);
  const [gamma, setGamma] = useState(5.0);

  // Dynamic constraints
  const [turnPenaltySec, setTurnPenaltySec] = useState(0);
  const [trafficFactor, setTrafficFactor] = useState(2.2);
  const [avoidTolls, setAvoidTolls] = useState(false);
  const [trafficEdges, setTrafficEdges] = useState([]);
  const [closeEdges, setCloseEdges] = useState([]);

  // Map interaction mode: origin | destination | traffic | closure
  const [mapMode, setMapMode] = useState("origin");

  // Computed outputs
  const [route, setRoute] = useState(null);
  const [alternatives, setAlternatives] = useState([]);
  const [selectedAltIdx, setSelectedAltIdx] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  // Load road graph on mount
  useEffect(() => {
    fetch(`${API_BASE}/graph`)
      .then((res) => {
        if (!res.ok) throw new Error("Failed to load road network");
        return res.json();
      })
      .then((data) => setGraph(data))
      .catch((err) => setError(err.message));
  }, []);

  const computeRoute = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const res = await fetch(`${API_BASE}/route`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          src,
          dst,
          objective,
          algorithm,
          alpha,
          beta,
          gamma,
          traffic_edges: trafficEdges,
          traffic_factor: trafficFactor,
          close_edges: closeEdges,
          turn_penalty_sec: turnPenaltySec,
          avoid_tolls: avoidTolls
        })
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Routing failed");
      }
      setRoute(data);
    } catch (err) {
      setRoute(null);
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [src, dst, objective, algorithm, alpha, beta, gamma, trafficEdges, trafficFactor, closeEdges, turnPenaltySec, avoidTolls]);

  const fetchAlternatives = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/alternatives?src=${encodeURIComponent(src)}&dst=${encodeURIComponent(dst)}&k=5`);
      if (!res.ok) return;
      const data = await res.json();
      setAlternatives(data);
      setSelectedAltIdx(null);
    } catch {
      // Ignore silent background alt failure
    }
  }, [src, dst]);

  useEffect(() => {
    computeRoute();
  }, [computeRoute]);

  useEffect(() => {
    fetchAlternatives();
  }, [fetchAlternatives]);

  const nodeOptions = useMemo(() => graph.nodes.map((n) => n.id), [graph.nodes]);

  const trafficSet = useMemo(() => new Set(trafficEdges.map(([u, v]) => edgeKey(u, v))), [trafficEdges]);
  const closedSet = useMemo(() => new Set(closeEdges.map(([u, v]) => edgeKey(u, v))), [closeEdges]);

  const toggleEdgeInList = (setter, u, v, bidirectional = true) => {
    setter((prev) => {
      const hasUV = prev.some(([a, b]) => a === u && b === v);
      if (hasUV) {
        return prev.filter(([a, b]) => !((a === u && b === v) || (bidirectional && a === v && b === u)));
      }
      const additions = [[u, v]];
      if (bidirectional && graph.edges.some((e) => e.u === v && e.v === u)) {
        additions.push([v, u]);
      }
      return [...prev, ...additions];
    });
  };

  const handleNodeClick = (nodeId) => {
    if (mapMode === "origin") {
      setSrc(nodeId);
    } else if (mapMode === "destination") {
      setDst(nodeId);
    }
  };

  const handleEdgeClick = (edge) => {
    if (mapMode === "traffic") {
      toggleEdgeInList(setTrafficEdges, edge.u, edge.v, true);
    } else if (mapMode === "closure") {
      toggleEdgeInList(setCloseEdges, edge.u, edge.v, true);
    }
  };

  const swapEndpoints = () => {
    setSrc(dst);
    setDst(src);
  };

  const presetAvenueTraffic = () => {
    setTrafficEdges([
      ["N2_0", "N2_1"],
      ["N2_1", "N2_0"],
      ["N2_1", "N2_2"],
      ["N2_2", "N2_1"],
      ["N2_2", "N2_3"],
      ["N2_3", "N2_2"],
      ["N2_3", "N2_4"],
      ["N2_4", "N2_3"]
    ]);
    setTrafficFactor(3.0);
  };

  const presetCloseShortcut = () => {
    setCloseEdges([["N0_0", "N1_1"]]);
  };

  const clearConstraints = () => {
    setTrafficEdges([]);
    setCloseEdges([]);
    setTurnPenaltySec(0);
    setAvoidTolls(false);
  };

  const routePositions = useMemo(() => {
    if (!route?.geojson?.geometry?.coordinates) return [];
    if (route.geojson.geometry.type === "Point") {
      const [lon, lat] = route.geojson.geometry.coordinates;
      return [[lat, lon]];
    }
    return route.geojson.geometry.coordinates.map(([lon, lat]) => [lat, lon]);
  }, [route]);

  const altPositions = useMemo(() => {
    if (selectedAltIdx === null || !alternatives[selectedAltIdx]) return [];
    const coords = alternatives[selectedAltIdx].geojson?.geometry?.coordinates || [];
    return coords.map(([lon, lat]) => [lat, lon]);
  }, [alternatives, selectedAltIdx]);

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-icon">
            <Navigation size={18} />
          </div>
          <div>
            <h1>Intelligent Route Planner</h1>
            <p>Dijkstra · A* · Multi-Criteria · Dynamics</p>
          </div>
        </div>

        <section className="section-card">
          <div className="section-title">
            <span>Origin & Destination</span>
            <span style={{ color: "var(--accent)", textTransform: "none", letterSpacing: 0 }}>
              Click map nodes
            </span>
          </div>

          <div className="pill-group">
            <button
              type="button"
              className={`pill-btn ${mapMode === "origin" ? "active-emerald" : ""}`}
              onClick={() => setMapMode("origin")}
            >
              Pick Origin
            </button>
            <button
              type="button"
              className={`pill-btn ${mapMode === "destination" ? "active-rose" : ""}`}
              onClick={() => setMapMode("destination")}
            >
              Pick Destination
            </button>
            <button
              type="button"
              className={`pill-btn ${mapMode === "traffic" ? "active-amber" : ""}`}
              onClick={() => setMapMode("traffic")}
            >
              <TrafficCone size={13} /> Toggle Traffic
            </button>
            <button
              type="button"
              className={`pill-btn ${mapMode === "closure" ? "active-rose" : ""}`}
              onClick={() => setMapMode("closure")}
            >
              <AlertTriangle size={13} /> Toggle Closure
            </button>
          </div>

          <div className="node-row">
            <div className="field">
              <label>Source</label>
              <select value={src} onChange={(e) => setSrc(e.target.value)}>
                {nodeOptions.map((id) => (
                  <option key={id} value={id}>
                    {id}
                  </option>
                ))}
              </select>
            </div>
            <button type="button" className="icon-btn" title="Swap Source & Destination" onClick={swapEndpoints}>
              <ArrowLeftRight size={15} />
            </button>
            <div className="field">
              <label>Destination</label>
              <select value={dst} onChange={(e) => setDst(e.target.value)}>
                {nodeOptions.map((id) => (
                  <option key={id} value={id}>
                    {id}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </section>

        <section className="section-card">
          <div className="section-title">
            <span>Routing Objective</span>
          </div>
          <div className="pill-group">
            {OBJECTIVES.map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                type="button"
                className={`pill-btn ${objective === id ? "active" : ""}`}
                onClick={() => setObjective(id)}
              >
                <Icon size={13} />
                {label}
              </button>
            ))}
          </div>

          {objective !== "weighted" && turnPenaltySec === 0 && (
            <div className="field">
              <label>Graph Search Algorithm</label>
              <div className="pill-group cols-3">
                {[
                  { id: "auto", label: "Auto" },
                  { id: "astar", label: "A*" },
                  { id: "dijkstra", label: "Dijkstra" }
                ].map((alg) => (
                  <button
                    key={alg.id}
                    type="button"
                    className={`pill-btn ${algorithm === alg.id ? "active" : ""}`}
                    onClick={() => setAlgorithm(alg.id)}
                  >
                    {alg.label}
                  </button>
                ))}
              </div>
            </div>
          )}

          {objective === "weighted" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 8, marginTop: 4 }}>
              <div className="slider-row">
                <div className="slider-header">
                  <span>α Time Weight</span>
                  <strong>{alpha.toFixed(1)}</strong>
                </div>
                <input
                  type="range"
                  min="0"
                  max="5"
                  step="0.1"
                  value={alpha}
                  onChange={(e) => setAlpha(parseFloat(e.target.value))}
                />
              </div>
              <div className="slider-row">
                <div className="slider-header">
                  <span>β Distance Weight (/km)</span>
                  <strong>{beta.toFixed(1)}</strong>
                </div>
                <input
                  type="range"
                  min="0"
                  max="5"
                  step="0.1"
                  value={beta}
                  onChange={(e) => setBeta(parseFloat(e.target.value))}
                />
              </div>
              <div className="slider-row">
                <div className="slider-header">
                  <span>γ Toll Penalty</span>
                  <strong>{gamma.toFixed(1)}</strong>
                </div>
                <input
                  type="range"
                  min="0"
                  max="50"
                  step="1"
                  value={gamma}
                  onChange={(e) => setGamma(parseFloat(e.target.value))}
                />
              </div>
            </div>
          )}
        </section>

        <section className="section-card">
          <div className="section-title">
            <span>Live Constraints & Dynamics</span>
            <button
              type="button"
              onClick={clearConstraints}
              style={{
                background: "none",
                border: "none",
                color: "var(--accent)",
                fontSize: 11,
                cursor: "pointer",
                padding: 0
              }}
            >
              Reset all
            </button>
          </div>

          <div className="slider-row">
            <div className="slider-header">
              <span>Turn Penalty</span>
              <strong>{turnPenaltySec}s / turn</strong>
            </div>
            <input
              type="range"
              min="0"
              max="30"
              step="1"
              value={turnPenaltySec}
              onChange={(e) => setTurnPenaltySec(parseFloat(e.target.value))}
            />
          </div>

          <div className="slider-row">
            <div className="slider-header">
              <span>Congestion Multiplier</span>
              <strong>{trafficFactor.toFixed(1)}x</strong>
            </div>
            <input
              type="range"
              min="1"
              max="4"
              step="0.2"
              value={trafficFactor}
              onChange={(e) => setTrafficFactor(parseFloat(e.target.value))}
            />
          </div>

          <label className="toggle-row">
            <span>Avoid Toll Roads</span>
            <input type="checkbox" checked={avoidTolls} onChange={(e) => setAvoidTolls(e.target.checked)} />
          </label>

          <div className="pill-group">
            <button type="button" className="pill-btn" onClick={presetAvenueTraffic}>
              Congest Toll Ave
            </button>
            <button type="button" className="pill-btn" onClick={presetCloseShortcut}>
              Close Link N0_0→N1_1
            </button>
          </div>

          {(trafficEdges.length > 0 || closeEdges.length > 0) && (
            <div style={{ fontSize: 11, color: "var(--muted)" }}>
              Active: {trafficEdges.length} congested edges · {closeEdges.length} closed edges
            </div>
          )}
        </section>

        {error && <div className="error-banner">{error}</div>}

        {route && (
          <section className="section-card">
            <div className="section-title">
              <span>Computed Route Telemetry</span>
              <span>{loading ? "Updating..." : route.stats?.algorithm}</span>
            </div>

            <div className="stats-grid">
              <div className="stat-box">
                <div className="stat-label">ETA</div>
                <div className="stat-value" style={{ color: "var(--emerald)" }}>
                  {route.eta_sec}s
                </div>
              </div>
              <div className="stat-box">
                <div className="stat-label">Distance</div>
                <div className="stat-value">{route.distance_m}m</div>
              </div>
              <div className="stat-box">
                <div className="stat-label">Toll Gates</div>
                <div className="stat-value" style={{ color: route.tolls > 0 ? "var(--amber)" : "var(--text)" }}>
                  {route.tolls}
                </div>
              </div>
              <div className="stat-box">
                <div className="stat-label">Turns / Explored</div>
                <div className="stat-value" style={{ fontSize: 14 }}>
                  {route.turns_count} turns · {route.stats?.nodes_explored}n
                </div>
              </div>
            </div>

            <div className="path-chips">
              {route.path.map((n, idx) => (
                <span key={`${n}-${idx}`} style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                  <span className="node-chip">{n}</span>
                  {idx < route.path.length - 1 && <span style={{ color: "var(--muted)" }}>→</span>}
                </span>
              ))}
            </div>
          </section>
        )}

        <section className="section-card">
          <div className="section-title">
            <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
              <GitBranch size={12} /> Pareto Alternatives
            </span>
            <span>Click to compare</span>
          </div>
          {alternatives.length === 0 ? (
            <div style={{ fontSize: 12, color: "var(--muted)" }}>No alternatives available.</div>
          ) : (
            alternatives.map((alt, idx) => (
              <div
                key={idx}
                className={`alt-item ${selectedAltIdx === idx ? "selected" : ""}`}
                onClick={() => setSelectedAltIdx((cur) => (cur === idx ? null : idx))}
              >
                <div className="alt-meta">
                  <span>{alt.time_sec}s</span>
                  <span>{alt.dist_m}m</span>
                  <span style={{ color: alt.tolls > 0 ? "var(--amber)" : "var(--emerald)" }}>
                    {alt.tolls} tolls
                  </span>
                </div>
                <div style={{ fontSize: 11, color: "var(--muted)", fontFamily: "JetBrains Mono, monospace" }}>
                  {alt.path.join(" → ")}
                </div>
              </div>
            ))
          )}
        </section>
      </aside>

      <main className="map-pane">
        <MapContainer center={[12.904, 77.504]} zoom={16} style={{ height: "100%", width: "100%" }}>
          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          />

          {/* Base Road Graph Edges */}
          {graph.edges.map((e) => {
            const key = edgeKey(e.u, e.v);
            const isClosed = closedSet.has(key);
            const isTraffic = trafficSet.has(key);
            let color = "#475569";
            let weight = 3;
            let dashArray = undefined;
            if (e.road_class === "primary") {
              color = "#f59e0b";
              weight = 4.5;
            } else if (e.one_way) {
              color = "#38bdf8";
              dashArray = "6 4";
            }
            if (isTraffic) {
              color = "#fb923c";
              weight = 6;
            }
            if (isClosed) {
              color = "#f43f5e";
              weight = 4;
              dashArray = "4 6";
            }
            return (
              <Polyline
                key={key}
                positions={[
                  [e.lat_u, e.lon_u],
                  [e.lat_v, e.lon_v]
                ]}
                pathOptions={{ color, weight, opacity: isClosed ? 0.85 : 0.7, dashArray }}
                eventHandlers={{
                  click: () => handleEdgeClick(e)
                }}
              >
                <Tooltip sticky>
                  <div>
                    <strong>
                      {e.u} → {e.v}
                    </strong>{" "}
                    ({e.road_class})
                    <br />
                    {e.distance_m}m @ {e.speed_kph} km/h · Toll: {e.toll}
                    {e.one_way ? " · One-way" : ""}
                    {isTraffic ? ` · Traffic ${trafficFactor}x` : ""}
                    {isClosed ? " · CLOSED" : ""}
                  </div>
                </Tooltip>
              </Polyline>
            );
          })}

          {/* Pareto Alternative Overlay */}
          {altPositions.length > 1 && (
            <Polyline
              positions={altPositions}
              pathOptions={{ color: "#a855f7", weight: 6, opacity: 0.8, dashArray: "8 6" }}
            />
          )}

          {/* Active Optimal Route */}
          {routePositions.length > 1 && (
            <Polyline positions={routePositions} pathOptions={{ color: "#10b981", weight: 7, opacity: 0.95 }} />
          )}

          {/* Intersection Nodes */}
          {graph.nodes.map((node) => {
            const isSrc = node.id === src;
            const isDst = node.id === dst;
            const fillColor = isSrc ? "#10b981" : isDst ? "#f43f5e" : "#0f172a";
            const color = isSrc ? "#ecfdf5" : isDst ? "#fff1f2" : "#38bdf8";
            return (
              <CircleMarker
                key={node.id}
                center={[node.lat, node.lon]}
                radius={isSrc || isDst ? 9 : 6}
                pathOptions={{ color, fillColor, fillOpacity: 1, weight: isSrc || isDst ? 3 : 2 }}
                eventHandlers={{
                  click: () => handleNodeClick(node.id)
                }}
              >
                <Tooltip direction="top" offset={[0, -6]}>
                  <span>
                    {node.id} {isSrc ? "(Origin)" : isDst ? "(Destination)" : ""}
                  </span>
                </Tooltip>
              </CircleMarker>
            );
          })}
        </MapContainer>

        <div className="map-legend">
          <div style={{ fontWeight: 600, fontSize: 12, marginBottom: 2 }}>Network Legend</div>
          <div className="legend-item">
            <span className="swatch" style={{ background: "#10b981" }} /> Optimal Route
          </div>
          <div className="legend-item">
            <span className="swatch" style={{ background: "#a855f7" }} /> Pareto Alternative
          </div>
          <div className="legend-item">
            <span className="swatch" style={{ background: "#f59e0b" }} /> Primary Toll Ave (70 km/h)
          </div>
          <div className="legend-item">
            <span className="swatch" style={{ background: "#38bdf8" }} /> One-Way Link (50 km/h)
          </div>
          <div className="legend-item">
            <span className="swatch" style={{ background: "#fb923c" }} /> Congested Edge
          </div>
          <div className="legend-item">
            <span className="swatch" style={{ background: "#f43f5e" }} /> Closed Road
          </div>
        </div>

        {route?.segments?.length > 0 && (
          <div className="segments-drawer">
            <div style={{ fontWeight: 600, marginBottom: 6, fontSize: 12 }}>
              Route Segments ({route.segments.length})
            </div>
            <table className="segments-table">
              <thead>
                <tr>
                  <th>Edge</th>
                  <th>Class</th>
                  <th>Dist</th>
                  <th>Time</th>
                  <th>Toll</th>
                </tr>
              </thead>
              <tbody>
                {route.segments.map((seg, i) => (
                  <tr key={`${seg.u}-${seg.v}-${i}`}>
                    <td>
                      {seg.u}→{seg.v}
                    </td>
                    <td>{seg.road_class}</td>
                    <td>{seg.distance_m}m</td>
                    <td>{seg.time_sec}s</td>
                    <td>{seg.toll}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </main>
    </div>
  );
}

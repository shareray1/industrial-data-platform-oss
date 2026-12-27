/* Explicit, local-only sample data for the Community UI preview. */
(function () {
  const params = new URLSearchParams(window.location.search);
  const localHost = ["localhost", "127.0.0.1"].includes(window.location.hostname);
  if (localHost && params.get("demo") === "1") sessionStorage.setItem("idp-community-demo", "1");
  const enabled = localHost && sessionStorage.getItem("idp-community-demo") === "1";
  if (!enabled) return;

  const values = {
    pool_temp_c: [17.2, "°C"],
    spray_box_return_temp_c: [20.1, "°C"],
    vacuum_box_return_temp_c: [19.6, "°C"],
    gearbox_return_temp_c: [20.4, "°C"],
    ambient_wet_bulb_c: [13.8, "°C"],
    ambient_dry_bulb_c: [21.4, "°C"],
    ambient_rh_pct: [56, "%"],
    tower_1_inlet_temp_c: [20.2, "°C"],
    tower_1_outlet_temp_c: [17.4, "°C"],
    tower_1_status: [1, "bool"],
    tower_2_inlet_temp_c: [20.0, "°C"],
    tower_2_outlet_temp_c: [17.9, "°C"],
    tower_2_status: [1, "bool"],
    tower_3_inlet_temp_c: [19.9, "°C"],
    tower_3_outlet_temp_c: [18.1, "°C"],
    tower_3_status: [0, "bool"],
  };
  const points = Object.fromEntries(Object.entries(values).map(([code, [value, unit]]) => [code, {
    value, unit, quality: "good", source: "demo", source_ts: new Date().toISOString(),
  }]));
  const towers = [1, 2, 3].map((n) => ({
    id: `tower-${n}`, name: `${n}#冷却塔`,
    inlet_temp_point: `tower_${n}_inlet_temp_c`,
    outlet_temp_point: `tower_${n}_outlet_temp_c`,
    status_point: `tower_${n}_status`,
  }));

  function response(path) {
    const url = new URL(path, window.location.origin);
    const now = new Date();
    if (url.pathname === "/api/latest") {
      return { server_time: now.toISOString(), points,
        live_source: { state: "demo", live: false, endpoint_name: "sample-data" } };
    }
    if (url.pathname === "/api/config") return { config: { towers, control: { tower_limit_approach_c: 3 } } };
    if (url.pathname === "/api/health") return { health: { groups: [] }, demo: true };
    if (url.pathname === "/api/history") {
      const code = url.searchParams.get("point_code");
      const base = Number(values[code]?.[0]);
      return { readings: Number.isFinite(base) ? Array.from({ length: 24 }, (_, i) => ({
        value: +(base + Math.sin(i / 3) * 0.35).toFixed(2),
        quality: "good", source_ts: new Date(now.getTime() - (23 - i) * 3600000).toISOString(),
      })) : [] };
    }
    if (url.pathname === "/api/recommendations/latest") return { recommendation: null };
    if (url.pathname === "/api/robot-alarms/recent") return { events: [] };
    if (url.pathname === "/api/plc-chiller/latest" || url.pathname === "/api/pump-tower/latest") {
      return { points: {}, source: "demo" };
    }
    return { rows: [], readings: [], events: [], demo: true };
  }

  window.SmartOpsDemo = { enabled, response };
  document.addEventListener("DOMContentLoaded", () => {
    const banner = document.createElement("div");
    banner.className = "idp-demo-banner";
    banner.textContent = "COMMUNITY DEMO · 示例数据 · 未连接现场设备";
    document.body.prepend(banner);
  });
})();

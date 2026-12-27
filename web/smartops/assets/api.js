(function () {
  async function request(path, options = {}) {
    if (window.SmartOpsDemo?.enabled && (!options.method || options.method === "GET")) {
      return window.SmartOpsDemo.response(path);
    }
    const response = await fetch(path, {
      cache: "no-store",
      headers: { Accept: "application/json", ...(options.headers || {}) },
      ...options,
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(payload.desp || payload.error || `HTTP ${response.status}: ${path}`);
    }
    if (payload.result && payload.result !== "success") {
      throw new Error(payload.desp || payload.error || "API returned error");
    }
    return payload;
  }

  async function postJson(path, body) {
    void path;
    void body;
    throw new Error("Community 前端仅供只读展示，不发送控制或手动写入请求");
  }

  window.SmartOpsApi = {
    latest: () => request("/api/latest"),
    robotAlarmRecent: () => request("/api/robot-alarms/recent"),
    plcChillerLatest: () => request("/api/plc-chiller/latest"),
    pumpTowerLatest: (force = false) => request(`/api/pump-tower/latest${force ? "?refresh=1" : ""}`),
    config: () => request("/api/config"),
    health: () => request("/api/health"),
    recommendation: () => request("/api/recommendations/latest"),
    weatherForecast: () => request("/api/weather/forecast"),
    history: (pointCode, hours = 24) => request(`/api/history?point_code=${encodeURIComponent(pointCode)}&hours=${hours}`),
    pumpProductPairs: (period = "") => request(`/api/analysis/pump-product-pairs${period ? `?period=${encodeURIComponent(period)}` : ""}`),
    dailyReport: (date) => request(`/api/reports/daily${date ? `?date=${encodeURIComponent(date)}` : ""}`),
    manualSnapshot: (payload) => postJson("/api/manual-snapshot", payload),
    pumpFrequencyWrite: (payload) => postJson("/api/pump-frequency/write", payload),
    deviceCommand: (commandId) => request(`/api/device-commands/${encodeURIComponent(commandId)}`),
  };
})();

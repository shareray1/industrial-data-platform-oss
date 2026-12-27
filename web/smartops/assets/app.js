(function () {
  const API = window.SmartOpsApi;
  const C = window.SmartOpsComponents;
  const Charts = window.SmartOpsCharts;
  const page = document.body.dataset.page;
  let waterPumpFrequencyRequestId = 0;
  let pumpFrequencyWriteSubmitting = false;

  const ENV_CODES = [
    ["ambient_wet_bulb_c", "湿球温度"],
    ["ambient_dry_bulb_c", "干球温度"],
    ["ambient_dew_point_c", "露点温度"],
    ["ambient_rh_pct", "相对湿度"],
    ["ambient_temp_c", "环境温度"],
  ];
  const TREND_CODES = [
    ["pool_temp_c", "水池温度", "#34d399"],
    ["gearbox_return_temp_c", "齿轮箱回水", "#fb7185"],
    ["vacuum_box_return_temp_c", "真空箱回水", "#f97316"],
    ["spray_box_return_temp_c", "喷淋箱回水", "#facc15"],
    ["ambient_wet_bulb_c", "湿球温度", "#22d3ee"],
    ["ambient_dry_bulb_c", "干球温度", "#fbbf24"],
    ["ambient_dew_point_c", "露点温度", "#a78bfa"],
    ["tower_1_outlet_temp_c", "塔1出水", "#38bdf8"],
    ["tower_2_outlet_temp_c", "塔2出水", "#2dd4bf"],
    ["tower_3_outlet_temp_c", "塔3出水", "#86efac"],
  ];
  const WATER_METRIC_CODES = [
    ["pool_temp_c", "水池温度"],
    ["ambient_wet_bulb_c", "湿球温度"],
    ["manual_flow_m3h", "供水流量"],
    ["tower_1_outlet_temp_c", "塔1出水"],
    ["tower_2_outlet_temp_c", "塔2出水"],
    ["tower_3_outlet_temp_c", "塔3出水"],
    ["gearbox_return_temp_c", "齿轮箱回水"],
    ["vacuum_box_return_temp_c", "真空箱回水"],
    ["spray_box_return_temp_c", "喷淋箱回水"],
  ];
  const BARREL_WEIGHT_GROUPS = [
    {
      title: "PERT料桶",
      note: "电子磅 PLC 192.0.2.70",
      codes: Array.from({ length: 8 }, (_, index) => `phase_1_barrel_${index + 1}_weight_kg`),
    },
    {
      title: "PPR料桶",
      note: "电子磅 PLC 192.0.2.74",
      codes: Array.from({ length: 4 }, (_, index) => `phase_2_barrel_${index + 1}_weight_kg`),
    },
  ];
  const BARREL_ALARM_CONTACTS = [
    { code: "pert_barrel_1_4_alarm", label: "PERT 1-4#料桶", plc: "71号PLC", address: "Q3.2" },
    { code: "pert_barrel_5_8_alarm", label: "PERT 5-8#料桶", plc: "72号PLC", address: "Q3.2" },
    { code: "ppr_barrel_1_4_alarm", label: "PPR 1-4#料桶", plc: "73号PLC", address: "Q3.2" },
  ];
  const WATER_TREND_CODES = [
    ["pool_temp_c", "水池温度", "#34d399"],
    ["pump_tower_return_1_temp_c", "回水1温度", "#38bdf8"],
    ["pump_tower_return_2_temp_c", "回水2温度", "#2dd4bf"],
    ["pump_tower_return_3_temp_c", "回水3温度", "#fb7185"],
  ];
  const WATER_PUMP_FREQUENCY_TREND_CODES = [
    ["water_pump_1_frequency_hz", "1#水泵", "#64748b"],
    ["water_pump_2_frequency_hz", "2#水泵", "#38bdf8"],
    ["water_pump_3_frequency_hz", "3#水泵", "#a78bfa"],
    ["water_pump_4_frequency_hz", "4#水泵", "#34d399"],
    ["water_pump_5_frequency_hz", "5#水泵", "#fbbf24"],
    ["water_pump_6_frequency_hz", "6#水泵", "#fb7185"],
  ];
  const PUMP_FREQUENCY_WRITE_TARGET_CODES = {
    cooling_pump_1_frequency_hz: "cooling_pump_1_set_frequency_hz",
  };
  const WRITABLE_PUMP_FREQUENCY_CODES = new Set(Object.values(PUMP_FREQUENCY_WRITE_TARGET_CODES));
  const CHILLER_METRIC_CODES = [
    ["chiller_plc_health", "PLC采集"],
    ["chiller_sample_temp_c", "当前温度 PV"],
    ["chiller_set_temp_c", "设定温度 SV"],
    ["chiller_chilled_outlet_temp_c", "冷冻出水"],
    ["chiller_chilled_inlet_temp_c", "冷冻进水"],
    ["chiller_cooling_outlet_temp_c", "冷却出水"],
    ["chiller_cooling_inlet_temp_c", "冷却进水"],
    ["chiller_1_summary", "1#压缩机"],
    ["chiller_2_summary", "2#压缩机"],
    ["chiller_alarm_summary", "报警总览"],
  ];
  const CHILLER_TREND_CODES = [
    ["chiller_sample_temp_c", "当前温度 PV", "#34d399"],
    ["chiller_chilled_outlet_temp_c", "冷冻出水", "#38bdf8"],
    ["chiller_cooling_outlet_temp_c", "冷却出水", "#fb7185"],
  ];
  const WATER_POINT_CODES = [
    "pool_temp_c",
    "manual_flow_m3h",
    "tower_1_outlet_temp_c",
    "tower_2_outlet_temp_c",
    "tower_3_outlet_temp_c",
    "gearbox_return_temp_c",
    "vacuum_box_return_temp_c",
    "spray_box_return_temp_c",
    "workshop_supply_pump_1a_status",
    "workshop_supply_pump_1b_status",
    "workshop_supply_pump_2a_status",
    "workshop_supply_pump_2b_status",
    "workshop_supply_pump_3a_status",
    "workshop_supply_pump_3b_status",
    "pool_pump_status",
    "water_pump_1_status",
    "water_pump_1_fault_status",
    "water_pump_1_temp_c",
    "water_pump_1_fault_code",
    "water_pump_1_frequency_hz",
    "water_pump_1_current_a",
    "water_pump_2_status",
    "water_pump_2_fault_status",
    "water_pump_2_temp_c",
    "water_pump_2_fault_code",
    "water_pump_2_frequency_hz",
    "water_pump_2_current_a",
    "water_pump_3_status",
    "water_pump_3_fault_status",
    "water_pump_3_temp_c",
    "water_pump_3_fault_code",
    "water_pump_3_frequency_hz",
    "water_pump_3_current_a",
    "water_pump_4_status",
    "water_pump_4_fault_status",
    "water_pump_4_temp_c",
    "water_pump_4_fault_code",
    "water_pump_4_frequency_hz",
    "water_pump_4_current_a",
    "water_pump_5_status",
    "water_pump_5_fault_status",
    "water_pump_5_temp_c",
    "water_pump_5_fault_code",
    "water_pump_5_frequency_hz",
    "water_pump_5_current_a",
    "water_pump_6_status",
    "water_pump_6_fault_status",
    "water_pump_6_temp_c",
    "water_pump_6_fault_code",
    "water_pump_6_frequency_hz",
    "water_pump_6_current_a",
    "cooling_pump_1_status",
    "cooling_pump_1_fault_status",
    "cooling_pump_1_temp_c",
    "cooling_pump_1_fault_code",
    "cooling_pump_1_frequency_hz",
    "cooling_pump_1_set_frequency_hz",
    "cooling_pump_1_current_a",
    "cooling_pump_2_status",
    "cooling_pump_2_fault_status",
    "cooling_pump_2_temp_c",
    "cooling_pump_2_fault_code",
    "cooling_pump_2_frequency_hz",
    "cooling_pump_2_set_frequency_hz",
    "cooling_pump_2_current_a",
    "cooling_pump_3_status",
    "cooling_pump_3_fault_status",
    "cooling_pump_3_temp_c",
    "cooling_pump_3_fault_code",
    "cooling_pump_3_frequency_hz",
    "cooling_pump_3_set_frequency_hz",
    "cooling_pump_3_current_a",
    "chilled_pump_1_status",
    "chilled_pump_1_fault_status",
    "chilled_pump_1_temp_c",
    "chilled_pump_1_fault_code",
    "chilled_pump_1_frequency_hz",
    "chilled_pump_1_set_frequency_hz",
    "chilled_pump_1_current_a",
    "chilled_pump_2_status",
    "chilled_pump_2_fault_status",
    "chilled_pump_2_temp_c",
    "chilled_pump_2_fault_code",
    "chilled_pump_2_frequency_hz",
    "chilled_pump_2_set_frequency_hz",
    "chilled_pump_2_current_a",
    "chilled_pump_3_status",
    "chilled_pump_3_fault_status",
    "chilled_pump_3_temp_c",
    "chilled_pump_3_fault_code",
    "chilled_pump_3_frequency_hz",
    "chilled_pump_3_set_frequency_hz",
    "chilled_pump_3_current_a",
    "cooling_tower_fan_1_status",
    "cooling_tower_fan_1_fault_status",
    "cooling_tower_fan_1_current_a",
    "cooling_tower_fan_2_status",
    "cooling_tower_fan_2_fault_status",
    "cooling_tower_fan_2_current_a",
    "cooling_tower_fan_3_status",
    "cooling_tower_fan_3_fault_status",
    "cooling_tower_fan_3_current_a",
    "pipeline_1_pressure_mpa",
    "pipeline_2_pressure_mpa",
    "pipeline_3_pressure_mpa",
    "pipeline_1_pressure_set_mpa",
    "pipeline_2_pressure_set_mpa",
    "pipeline_3_pressure_set_mpa",
    "pump_tower_inlet_1_temp_c",
    "pump_tower_inlet_2_temp_c",
    "pump_tower_inlet_3_temp_c",
    "pump_tower_return_1_temp_c",
    "pump_tower_return_2_temp_c",
    "pump_tower_return_3_temp_c",
  ];
  const CHILLER_POINT_CODES = [
    "chiller_status",
    "chiller_condenser_tower_status",
    "chiller_power_kw",
    "plc_chiller_remote_local",
    "plc_chiller_start_stop_cmd",
    "plc_chiller_alarm_reset_cmd",
    "chiller_set_temp_c",
    "chiller_sample_temp_c",
    "plc_chiller_status_word_1",
    "plc_chiller_status_word_2",
    "chiller_chilled_outlet_temp_c",
    "chiller_chilled_inlet_temp_c",
    "chiller_cooling_inlet_temp_c",
    "chiller_cooling_outlet_temp_c",
    "chiller_1_high_pressure_bar",
    "chiller_1_low_pressure_bar",
    "chiller_1_discharge_temp_c",
    "chiller_1_suction_temp_c",
    "chiller_1_set_frequency_hz",
    "chiller_1_compressor_current_a",
    "chiller_1_running_frequency_hz",
    "chiller_1_expansion_valve_opening",
    "chiller_1_antifreeze_temp_c",
    "chiller_2_high_pressure_bar",
    "chiller_2_low_pressure_bar",
    "chiller_2_discharge_temp_c",
    "chiller_2_suction_temp_c",
    "chiller_2_set_frequency_hz",
    "chiller_2_compressor_current_a",
    "chiller_2_running_frequency_hz",
    "chiller_2_expansion_valve_opening",
    "chiller_2_antifreeze_temp_c",
    "plc_chiller_alarm_word_1",
    "plc_chiller_alarm_word_2",
    "plc_chiller_alarm_word_3",
    "plc_chiller_alarm_word_4",
    "plc_chiller_alarm_word_5",
    "plc_chiller_alarm_word_6",
    "plc_chiller_alarm_word_7",
  ];
  const MANUAL_SECTIONS = [
    {
      title: "水池与环境",
      fields: [
        { code: "pool_temp_c", label: "水池温度", type: "number", step: "0.1", suffix: "°C" },
        { code: "gearbox_return_temp_c", label: "齿轮箱冷却回水温度", type: "number", step: "0.1", suffix: "°C" },
        { code: "vacuum_box_return_temp_c", label: "真空箱回水温度", type: "number", step: "0.1", suffix: "°C" },
        { code: "spray_box_return_temp_c", label: "喷淋箱回水温度", type: "number", step: "0.1", suffix: "°C" },
        { code: "manual_flow_m3h", label: "手工流量", type: "number", step: "0.1", suffix: "m³/h", estimated: true },
      ],
    },
    {
      title: "冷却塔 1（双用途）",
      fields: towerFields(1),
    },
    {
      title: "冷却塔 2（直连水池）",
      fields: towerFields(2),
    },
    {
      title: "冷却塔 3（直连水池）",
      fields: towerFields(3),
    },
    {
      title: "冷冻机与泵",
      fields: [
        { code: "chiller_status", label: "冷冻机状态", type: "status" },
        { code: "pool_pump_status", label: "水池循环泵状态", type: "status" },
      ],
    },
    {
      title: "车间供水泵（三组一用一备）",
      fields: [
        { code: "workshop_supply_pump_1a_status", label: "供水泵组1 A泵状态", type: "status" },
        { code: "workshop_supply_pump_1b_status", label: "供水泵组1 B泵状态", type: "status" },
        { code: "workshop_supply_pump_2a_status", label: "供水泵组2 A泵状态", type: "status" },
        { code: "workshop_supply_pump_2b_status", label: "供水泵组2 B泵状态", type: "status" },
        { code: "workshop_supply_pump_3a_status", label: "供水泵组3 A泵状态", type: "status" },
        { code: "workshop_supply_pump_3b_status", label: "供水泵组3 B泵状态", type: "status" },
      ],
    },
  ];

  document.addEventListener("DOMContentLoaded", () => {
    init().catch((error) => markError(error));
  });

  async function init() {
    if (page === "dashboard") {
      await startAutoRefresh(renderDashboard);
    } else if (page === "devices") {
      await startAutoRefresh(renderDevicesPage);
    } else if (page === "trends") {
      await startAutoRefresh(renderTrendsPage);
    } else if (page === "water-data") {
      await startAutoRefresh(renderWaterDataPage);
    } else if (page === "barrel-weight") {
      await startAutoRefresh(renderBarrelWeightPage);
    } else if (page === "chiller-data") {
      await startAutoRefresh(renderChillerDataPage);
    } else if (page === "gas-data") {
      await startAutoRefresh(renderGasDataPage);
    } else if (page === "recommendations") {
      await startAutoRefresh(renderRecommendationsPage);
    } else if (page === "reports") {
      await renderReportsPage();
    } else if (page === "config") {
      await renderConfigPage();
    } else if (page === "manual-entry") {
      await renderManualEntryPage();
    }
  }

  async function startAutoRefresh(render, intervalMs = 5000) {
    let refreshing = false;
    const refresh = async () => {
      if (refreshing) return;
      refreshing = true;
      try {
        await render();
      } catch (error) {
        markError(error);
      } finally {
        refreshing = false;
      }
    };
    await refresh();
    setInterval(refresh, intervalMs);
  }

  async function loadBase(options = {}) {
    // Realtime paint must not wait for history/recommendation work. Those
    // endpoints may legitimately block on SQLite while the OPC UA snapshot
    // remains healthy.
    const [latestResult, configResult, healthResult] = await Promise.allSettled([
      API.latest(),
      API.config(),
      API.health(),
    ]);
    if (latestResult.status !== "fulfilled") {
      throw latestResult.reason || new Error("实时数据接口不可用");
    }
    const latest = latestResult.value;
    const config = configResult.status === "fulfilled" ? configResult.value : { config: {} };
    const health = healthResult.status === "fulfilled" ? healthResult.value : { health: null };
    const liveSource = latest.live_source || { state: "unavailable", live: false };
    markLiveSource(liveSource);
    markOk(latest.server_time, health.health);
    const data = {
      points: latest.points || {},
      liveSource,
      recommendation: null,
      config: config.config || {},
      health: health.health,
    };
    if (options.includeRecommendation !== false) {
      // Recommendation/history is an enhancement, not a prerequisite for the
      // first realtime paint.  It may touch SQLite and can complete later.
      API.recommendation().then((payload) => {
        const target = document.getElementById("nextActions");
        if (target && document.body.dataset.page === "dashboard") {
          C.renderNextActions(target, data.points, payload.recommendation || null, data.config);
        }
      }).catch(() => {});
    }
    return data;
  }

  async function renderDashboard() {
    const data = await loadBase();
    C.renderAgentStatus(document.getElementById("agentStatus"), data.points);
    C.renderReturnSummary(document.getElementById("returnSummary"), data.points, data.config, []);
    C.renderTowerStandardCard(document.getElementById("towerStandardCard"), data.points, data.config);
    C.renderTowerWorkTable(document.getElementById("towerWorkTable"), data.points, data.config);
    C.renderNextActions(document.getElementById("nextActions"), data.points, data.recommendation, data.config);
    C.renderMetrics(document.getElementById("environmentCards"), data.points, ENV_CODES);
    C.renderDevices(document.getElementById("deviceCards"), data.config, data.points, true);
    const stats = document.getElementById("poolStats24h");
    if (stats) stats.innerHTML = `<div class="empty">正在加载24小时统计...</div>`;
    renderDashboardHistory(data).catch((error) => {
      const statsPanel = document.getElementById("poolStats24h");
      if (statsPanel) statsPanel.innerHTML = `<div class="empty">24小时统计暂不可用，不影响实时总览。</div>`;
      console.warn(error);
    });
    renderMiniTrend().catch((error) => {
      const chart = document.getElementById("dashboardTrend");
      if (chart) chart.innerHTML = `<div class="empty">趋势数据暂不可用，不影响实时总览。</div>`;
      console.warn(error);
    });
  }

  async function renderDashboardHistory(data) {
    const [poolHourPayload, poolDayPayload] = await Promise.all([
      API.history("pool_temp_c", 1),
      API.history("pool_temp_c", 24),
    ]);
    const poolHourPoints = Charts.readingsToPoints(poolHourPayload.readings);
    const poolDayPoints = Charts.readingsToPoints(poolDayPayload.readings);
    C.renderReturnSummary(document.getElementById("returnSummary"), data.points, data.config, poolHourPoints);
    renderPoolStats24h(document.getElementById("poolStats24h"), poolDayPoints, data.config);
  }

  function renderPoolStats24h(el, points, config) {
    if (!el) return;
    const values = (points || []).map((point) => Number(point.value)).filter(Number.isFinite);
    if (!values.length) {
      el.innerHTML = `<div class="empty">暂无24小时水池温度数据</div>`;
      return;
    }
    const min = Math.min(...values);
    const max = Math.max(...values);
    const avg = values.reduce((sum, value) => sum + value, 0) / values.length;
    const spread = Math.max(max - min, 0);
    const avgPct = spread > 0 ? ((avg - min) / spread) * 100 : 50;
    el.innerHTML = `
      <div class="pool-stat-grid">
        ${poolStatCard("最低", min, "min")}
        ${poolStatCard("平均", avg, "avg")}
        ${poolStatCard("最高", max, "max")}
      </div>
      <div class="pool-range-card">
        <div class="pool-range-head">
          <span>24小时波动</span>
          <strong>${spread.toFixed(1)}°C</strong>
        </div>
        <div class="pool-range-track">
          <i style="left:${Math.min(96, Math.max(4, avgPct)).toFixed(1)}%"></i>
        </div>
        <p class="pool-range-note">整条表示过去24小时最低到最高的温度区间，白色标记表示平均值位置。</p>
        <div class="pool-range-labels">
          <span>最低 ${min.toFixed(1)}°C</span>
          <span>平均 ${avg.toFixed(1)}°C</span>
          <span>最高 ${max.toFixed(1)}°C</span>
        </div>
      </div>
    `;
  }

  function poolStatCard(label, value, kind) {
    return `
      <article class="pool-stat-card stat-${kind}">
        <span>${C.escapeHtml(label)}</span>
        <strong>${value.toFixed(1)}<small>°C</small></strong>
      </article>
    `;
  }

  async function renderMiniTrend() {
    const series = await Promise.all(
      [TREND_CODES[0], TREND_CODES[3]].map(async ([code, name, color]) => {
        const payload = await API.history(code, 24);
        return { name, color, points: Charts.readingsToPoints(payload.readings) };
      })
    );
    Charts.renderLineChart(document.getElementById("dashboardTrend"), series, { height: 280, unit: "°C" });
  }

  async function renderDevicesPage() {
    const data = await loadBase({ includeRecommendation: false });
    C.renderDevices(document.getElementById("deviceCards"), data.config, data.points);
    C.renderPointTable(document.getElementById("pointTable"), data.points);
  }

  async function renderTrendsPage() {
    const data = await loadBase({ includeRecommendation: false });
    const settled = await Promise.allSettled(
      TREND_CODES.map(async ([code, name, color]) => {
        const payload = await API.history(code, 24);
        return { name, color, points: Charts.readingsToPoints(payload.readings) };
      })
    );
    const series = settled
      .filter((result) => result.status === "fulfilled")
      .map((result) => result.value);
    if (!series.length) {
      throw new Error("趋势接口暂时没有返回可用数据。");
    }
    Charts.renderLineChart(document.getElementById("trendChart"), series, { height: 430, unit: "°C" });
    C.renderMetrics(document.getElementById("trendSummary"), data.points, TREND_CODES.map(([code, name]) => [code, name]));
    renderPumpProductPairs().catch((error) => {
      const chart = document.getElementById("pumpProductPairChart");
      if (chart) chart.innerHTML = `<div class="empty">产线负荷与水泵频率曲线暂不可用。</div>`;
      console.warn(error);
    });
  }

  async function renderPumpProductPairs() {
    const chart = document.getElementById("pumpProductPairChart");
    if (!chart) return;
    chart.innerHTML = `<div class="empty">正在加载产线负荷与水泵频率曲线...</div>`;
    const payload = await API.pumpProductPairs();
    const rows = payload.rows || [];
    const points = rows.map((row) => ({
      ...row,
      time: Date.parse(`${row.date}T00:00:00+08:00`),
      pertActiveCount: Number(row.pert_active_equipment_count),
      pprActiveCount: Number(row.ppr_active_equipment_count),
      pump2AvgHz: Number(row.water_pump_2_avg_hz),
      pump4AvgHz: Number(row.water_pump_4_avg_hz),
      pump2CoverageHours: Number(row.water_pump_2_coverage_hours),
      pump4CoverageHours: Number(row.water_pump_4_coverage_hours),
    })).filter((row) => Number.isFinite(row.time));

    Charts.renderDualAxisPairChart(chart, [
      {
        title: "PERT 开机数量 × 2#水泵频率",
        loadLabel: "PERT开机数",
        frequencyLabel: "2#水泵均频",
        loadColor: "#38bdf8",
        frequencyColor: "#fb7185",
        points: points.map((row) => ({
          time: row.time,
          loadValue: row.pertActiveCount,
          frequencyValue: row.pump2AvgHz,
          coverageHours: row.pump2CoverageHours,
        })),
      },
      {
        title: "PPR 开机数量 × 4#水泵频率",
        loadLabel: "PPR开机数",
        frequencyLabel: "4#水泵均频",
        loadColor: "#34d399",
        frequencyColor: "#a78bfa",
        points: points.map((row) => ({
          time: row.time,
          loadValue: row.pprActiveCount,
          frequencyValue: row.pump4AvgHz,
          coverageHours: row.pump4CoverageHours,
        })),
      },
    ]);
    renderPumpProductPairSummary(document.getElementById("pumpProductPairSummary"), points, payload);
  }

  function renderPumpProductPairSummary(el, points, payload) {
    if (!el) return;
    if (!points.length) {
      el.innerHTML = "";
      return;
    }
    const pump2Values = points.map((row) => row.pump2AvgHz).filter(Number.isFinite);
    const pump4Values = points.map((row) => row.pump4AvgHz).filter(Number.isFinite);
    const pertValues = points.map((row) => row.pertActiveCount).filter(Number.isFinite);
    const pprValues = points.map((row) => row.pprActiveCount).filter(Number.isFinite);
    el.innerHTML = [
      pairSummaryCard("日期范围", `${payload.start_date || "--"} 至 ${payload.end_date || "--"}`, `${points.length} 天有泵频率数据`),
      pairSummaryCard("PERT开机数", valueRange(pertValues, "台"), "对应 2#水泵"),
      pairSummaryCard("2#水泵均频", valueRange(pump2Values, "Hz", 1), "日均频率"),
      pairSummaryCard("PPR开机数", valueRange(pprValues, "台"), "对应 4#水泵"),
      pairSummaryCard("4#水泵均频", valueRange(pump4Values, "Hz", 1), "日均频率"),
    ].join("");
  }

  function pairSummaryCard(label, value, note) {
    return `
      <article class="load-pump-stat">
        <span>${C.escapeHtml(label)}</span>
        <strong>${C.escapeHtml(value)}</strong>
        <small>${C.escapeHtml(note)}</small>
      </article>
    `;
  }

  function valueRange(values, unit, digits = 0) {
    if (!values.length) return "--";
    const min = Math.min(...values);
    const max = Math.max(...values);
    if (Math.abs(max - min) < 1e-9) return `${min.toFixed(digits)}${unit}`;
    return `${min.toFixed(digits)}-${max.toFixed(digits)}${unit}`;
  }

  async function renderRecommendationsPage() {
    const data = await loadBase();
    C.renderRecommendation(document.getElementById("recommendationCard"), data.recommendation);
    C.renderJson(document.getElementById("recommendationData"), data.recommendation?.data || {});
  }

  async function renderWaterDataPage() {
    const data = await loadBase({ includeRecommendation: false });
    bindPumpFrequencyWriteUi();
    renderSupplySnapshot(document.getElementById("waterMetrics"), data.points, null);
    renderPumpGroups(document.getElementById("waterPumpGroups"), C.workshopPumpGroups(data.config, data.points));
    renderPumpTowerGroupedPanels(document.getElementById("pumpTowerGroupedPanels"), data.points);
    renderReturnCards(document.getElementById("waterReturnCards"), data.config, data.points);
    C.renderPointTable(document.getElementById("waterPointTable"), pickPoints(data.points, WATER_POINT_CODES, data.config));
    renderWaterTrendsSafe().catch((error) => {
      console.warn(error);
    });
    refreshPumpTowerAfterPaint().catch((error) => {
      renderSupplySnapshot(document.getElementById("waterMetrics"), data.points, { error });
    });
  }

  async function renderBarrelWeightPage() {
    const data = await loadBase({ includeRecommendation: false });
    const alarmPanel = document.getElementById("barrelAlarmPanel");
    renderBarrelAlarms(alarmPanel, data.points, null);
    if (BARREL_ALARM_CONTACTS.some((contact) => barrelAlarmState(data.points[contact.code]).kind === "alarm")) {
      API.robotAlarmRecent().then((payload) => renderBarrelAlarms(alarmPanel, data.points, payload.events || []))
        .catch(() => renderBarrelAlarms(alarmPanel, data.points, false));
    }
    renderBarrelWeights(document.getElementById("barrelWeightPanel"), data.points);
    renderBarrelWeightStatus(data.points);
  }

  function renderBarrelWeightStatus(points) {
    const codes = BARREL_WEIGHT_GROUPS.flatMap((group) => group.codes);
    const onlineCount = codes.filter((code) => hasPointValue(points[code]) && String(points[code].quality || "").toLowerCase() === "good").length;
    const alarmStates = BARREL_ALARM_CONTACTS.map((contact) => barrelAlarmState(points[contact.code]));
    const activeAlarmCount = alarmStates.filter((state) => state.kind === "alarm").length;
    const abnormalContactCount = alarmStates.filter((state) => state.kind === "communication").length;
    const status = document.getElementById("apiStatus");
    if (!status) return;
    if (activeAlarmCount > 0) {
      status.textContent = `${activeAlarmCount}项料桶报警`;
      status.className = "pill pill-danger";
    } else if (abnormalContactCount > 0 || onlineCount !== codes.length) {
      status.textContent = "报警接点通信异常";
      status.className = "pill pill-warn";
    } else {
      status.textContent = "3个报警接点正常";
      status.className = "pill pill-ok";
    }
    status.title = `重量点 ${onlineCount}/${codes.length} 在线，报警接点 ${BARREL_ALARM_CONTACTS.length - abnormalContactCount}/${BARREL_ALARM_CONTACTS.length} 在线`;
  }

  function renderBarrelAlarms(el, points, recentEvents = null) {
    if (!el) return;
    el.innerHTML = BARREL_ALARM_CONTACTS.map((contact) => {
      const point = points[contact.code];
      const state = barrelAlarmState(point);
      const robotNumber = ({pert_barrel_1_4_alarm:71, pert_barrel_5_8_alarm:72, ppr_barrel_1_4_alarm:73})[contact.code];
      const robotDetails = Object.entries(points).filter(([code, item]) => code.startsWith(`robot_${robotNumber}_alarm_`) && barrelAlarmState(item).kind === "alarm");
      const recent = (recentEvents || []).filter((event) => event.plc_ip === `192.0.2.${robotNumber}`);
      const cleared = new Set();
      const recentRaised = [];
      for (const event of recent) {
        if (event.event_kind === "cleared") cleared.add(event.address);
        if (event.event_kind === "raised" && recentRaised.length < 3) {
          recentRaised.push({ ...event, recovered: cleared.has(event.address) });
        }
      }
      const activeRows = robotDetails.map(([, item]) => `<div style="margin-top:6px">当前报警 · ${C.escapeHtml(item.display_name)} · ${C.escapeHtml(item.raw?.address || "")}<small style="display:block">${C.escapeHtml(item.source_ts || "")}</small></div>`).join("");
      const recentRows = recentRaised.map((event) => `<div style="margin-top:6px">近30分钟${event.recovered ? "已恢复" : "曾报警"} · ${C.escapeHtml(event.alarm_name)} · ${C.escapeHtml(event.address)}<small style="display:block">发生 ${C.escapeHtml(event.source_time || "")}</small></div>`).join("");
      const fallback = recentEvents === null ? "正在读取近期细节…" : recentEvents === false ? "近期细节暂不可用" : "近30分钟无细节报警记录";
      const detailHtml = state.kind === "alarm" ? `<div class="robot-alarm-details" style="grid-column:1/-1;width:100%;margin-top:10px;padding-top:10px;border-top:1px solid currentColor"><strong>细节报警 · ${({71:"PERT 1–4 · A/B",72:"PERT 5–8 · C/D",73:"PPR 1–4 · A/B"})[robotNumber]} · 192.0.2.${robotNumber}</strong>${activeRows}${recentRows}${!activeRows && !recentRows ? `<div style="margin-top:6px">${fallback}</div>` : ""}</div>` : "";
      return `
        <article class="barrel-alarm-card is-${C.escapeHtml(state.kind)}">
          <div class="barrel-alarm-icon">${state.kind === "alarm" ? "!" : state.kind === "normal" ? "✓" : "?"}</div>
          <div class="barrel-alarm-copy">
            <strong>${C.escapeHtml(contact.label)}</strong>
            <span>${C.escapeHtml(contact.plc)} · ${C.escapeHtml(contact.address)}</span>
          </div>
          <div class="barrel-alarm-state">
            <strong>${C.escapeHtml(state.label)}</strong>
            <time>${hasPointValue(point) ? C.escapeHtml(barrelUpdatedTime(point.ingested_at)) : "--"}</time>
          </div>
          ${detailHtml}
        </article>
      `;
    }).join("");
  }

  function barrelAlarmState(point) {
    if (!hasPointValue(point) || String(point?.quality || "").toLowerCase() !== "good") {
      return { kind: "communication", label: "通信异常" };
    }
    const active = point.value === true || Number(point.value) === 1 || String(point.value).toLowerCase() === "true";
    return active ? { kind: "alarm", label: "报警" } : { kind: "normal", label: "正常" };
  }

  async function renderWaterTrendsSafe() {
    const settled = await Promise.allSettled(
      WATER_TREND_CODES.map(async ([code, name, color]) => {
        const payload = await API.history(code, 24);
        return { name, color, points: Charts.readingsToPoints(payload.readings) };
      })
    );
    const tempSeries = settled
      .filter((result) => result.status === "fulfilled")
      .map((result) => result.value);
    if (tempSeries.length) {
      Charts.renderLineChart(document.getElementById("waterTrendChart"), tempSeries, { height: 410, unit: "°C" });
    } else {
      const tempChart = document.getElementById("waterTrendChart");
      if (tempChart) tempChart.innerHTML = `<div class="empty">温度趋势暂不可用，不影响实时数据展示。</div>`;
    }

    bindWaterPumpFrequencyControls();
    await renderWaterPumpFrequencyTrend();
  }

  function bindWaterPumpFrequencyControls() {
    const controls = document.getElementById("waterPumpFrequencyControls");
    if (!controls || controls.dataset.bound === "true") return;
    controls.dataset.bound = "true";
    restoreWaterPumpFrequencyControls();
    controls.addEventListener("change", () => {
      saveWaterPumpFrequencyControls();
      renderWaterPumpFrequencyTrend().catch((error) => {
        const chart = document.getElementById("waterPumpFrequencyTrend");
        if (chart) chart.innerHTML = `<div class="empty">水泵频率趋势加载失败。</div>`;
        console.warn(error);
      });
    });
  }

  async function renderWaterPumpFrequencyTrend() {
    const chart = document.getElementById("waterPumpFrequencyTrend");
    if (!chart) return;
    const requestId = waterPumpFrequencyRequestId + 1;
    waterPumpFrequencyRequestId = requestId;
    const selectedCodes = selectedWaterPumpFrequencyCodes();
    const hours = selectedWaterPumpFrequencyHours();
    updateWaterPumpFrequencyTitle(hours);
    if (!selectedCodes.length) {
      chart.innerHTML = `<div class="empty">请选择至少一台水泵。</div>`;
      return;
    }

    const selectedCodeSet = new Set(selectedCodes);
    const pumpFrequencySettled = await Promise.allSettled(
      WATER_PUMP_FREQUENCY_TREND_CODES
        .filter(([code]) => selectedCodeSet.has(code))
        .map(async ([code, name, color]) => {
          const payload = await API.history(code, hours);
          return { name, color, points: Charts.readingsToPoints(payload.readings) };
        })
    );
    if (requestId !== waterPumpFrequencyRequestId) return;
    const pumpFrequencySeries = pumpFrequencySettled
      .filter((result) => result.status === "fulfilled" && result.value.points.length)
      .map((result) => result.value);
    if (pumpFrequencySeries.length) {
      Charts.renderLineChart(chart, pumpFrequencySeries, { height: 320, unit: "Hz" });
    } else {
      chart.innerHTML = `<div class="empty">水泵频率趋势暂不可用。</div>`;
    }
  }

  function selectedWaterPumpFrequencyCodes() {
    return Array.from(document.querySelectorAll("[data-pump-frequency-toggle]"))
      .filter((input) => input.checked)
      .map((input) => input.value);
  }

  function selectedWaterPumpFrequencyHours() {
    const select = document.getElementById("waterPumpFrequencyHours");
    const hours = Number(select?.value || 24);
    return Number.isFinite(hours) && hours > 0 ? hours : 24;
  }

  function saveWaterPumpFrequencyControls() {
    try {
      localStorage.setItem("smartops.waterPumpFrequencyCodes", JSON.stringify(selectedWaterPumpFrequencyCodes()));
      localStorage.setItem("smartops.waterPumpFrequencyHours", String(selectedWaterPumpFrequencyHours()));
    } catch (error) {
      console.warn(error);
    }
  }

  function restoreWaterPumpFrequencyControls() {
    try {
      const savedCodes = JSON.parse(localStorage.getItem("smartops.waterPumpFrequencyCodes") || "null");
      const savedHours = localStorage.getItem("smartops.waterPumpFrequencyHours");
      if (Array.isArray(savedCodes) && savedCodes.length) {
        const savedCodeSet = new Set(savedCodes);
        document.querySelectorAll("[data-pump-frequency-toggle]").forEach((input) => {
          input.checked = savedCodeSet.has(input.value);
        });
      }
      const select = document.getElementById("waterPumpFrequencyHours");
      if (select && savedHours && Array.from(select.options).some((option) => option.value === savedHours)) {
        select.value = savedHours;
      }
    } catch (error) {
      console.warn(error);
    }
  }

  function updateWaterPumpFrequencyTitle(hours) {
    const chart = document.getElementById("waterPumpFrequencyTrend");
    const label = hours === 24 ? "24h" : hours % 24 === 0 ? `${hours / 24}天` : `${hours}小时`;
    const muted = chart?.closest(".panel")?.querySelector(".panel-head .muted");
    if (muted) muted.textContent = `${label} 水泵频率历史`;
  }

  async function refreshPumpTowerAfterPaint() {
    const pumpTowerResult = await API.pumpTowerLatest().catch((error) => ({ error }));
    const data = await loadBase({ includeRecommendation: false });
    if (pumpTowerResult.error) markPumpTowerError(pumpTowerResult.error);
    renderSupplySnapshot(document.getElementById("waterMetrics"), data.points, pumpTowerResult);
    renderPumpGroups(document.getElementById("waterPumpGroups"), C.workshopPumpGroups(data.config, data.points));
    renderPumpTowerGroupedPanels(document.getElementById("pumpTowerGroupedPanels"), data.points);
    renderReturnCards(document.getElementById("waterReturnCards"), data.config, data.points);
    C.renderPointTable(document.getElementById("waterPointTable"), pickPoints(data.points, WATER_POINT_CODES, data.config));
  }

  async function renderChillerDataPage() {
    const data = await loadBase({ includeRecommendation: false });
    renderChillerSnapshot(document.getElementById("chillerMetrics"), data.points, null);
    renderChillerHealthDetails(document.getElementById("chillerHealthDetails"), data.points);
    renderChillerStatusList(document.getElementById("chillerStatusList"), data.points);
    renderChillerGroupedPanels(document.getElementById("chillerGroupedPanels"), data.points);
    C.renderPointTable(document.getElementById("chillerPointTable"), pickPoints(data.points, CHILLER_POINT_CODES, data.config));
    await renderChillerTrendSafe();
    refreshChillerPlcAfterPaint().catch((error) => {
      renderChillerSnapshot(document.getElementById("chillerMetrics"), data.points, { error });
    });
  }

  async function renderChillerTrendSafe() {
    const settled = await Promise.allSettled(
      CHILLER_TREND_CODES.map(async ([code, name, color]) => {
        const payload = await API.history(code, 24);
        return { name, color, points: Charts.readingsToPoints(payload.readings) };
      })
    );
    const series = settled
      .filter((result) => result.status === "fulfilled")
      .map((result) => result.value);
    if (!series.length) {
      const chart = document.getElementById("chillerTrendChart");
      if (chart) chart.innerHTML = `<div class="empty">趋势数据暂不可用，不影响实时数据展示。</div>`;
      return;
    }
    Charts.renderLineChart(document.getElementById("chillerTrendChart"), series, { height: 410, unit: "°C" });
  }

  async function refreshChillerPlcAfterPaint() {
    const plcResult = await API.plcChillerLatest().catch((error) => ({ error }));
    const data = await loadBase({ includeRecommendation: false });
    renderChillerSnapshot(document.getElementById("chillerMetrics"), data.points, plcResult);
    renderChillerHealthDetails(document.getElementById("chillerHealthDetails"), data.points);
    renderChillerStatusList(document.getElementById("chillerStatusList"), data.points);
    renderChillerGroupedPanels(document.getElementById("chillerGroupedPanels"), data.points);
    C.renderPointTable(document.getElementById("chillerPointTable"), pickPoints(data.points, CHILLER_POINT_CODES, data.config));
  }

  function markPlcError(error) {
    const status = document.getElementById("apiStatus");
    if (status) {
      status.textContent = "PLC采集失败";
      status.className = "pill pill-warn";
      status.title = error.message || String(error);
    }
  }

  function markPumpTowerError(error) {
    const status = document.getElementById("apiStatus");
    if (status) {
      status.textContent = "水泵PLC采集失败";
      status.className = "pill pill-warn";
      status.title = error.message || String(error);
    }
  }

  async function renderGasDataPage() {
    const [latest, health] = await Promise.all([
      API.latest(),
      API.health().catch(() => ({ health: null })),
    ]);
    markLiveSource(latest.live_source || { state: "unavailable", live: false });
    markOk(latest.server_time, health.health);
    const list = document.getElementById("gasStatusList");
    if (list) {
      list.innerHTML = `
        <article class="trend-detail trend-warning">
          <span>点位接入状态</span>
          <strong>当前未发现供气相关标准点位</strong>
          <small>页面入口已保留，后续可按真实空压机、储气罐、主管压力和流量点位继续扩展。</small>
        </article>
      `;
    }
  }

  async function renderReportsPage() {
    const reportPayload = await API.dailyReport();
    markOk(reportPayload.server_time);
    const report = reportPayload.report || {};
    const cards = document.getElementById("reportCards");
    if (cards) {
      cards.innerHTML = [
        card("水池达标率", percent(report.pool_temperature?.in_range_rate), "目标 15-18°C"),
        card("水池样本数", report.pool_temperature?.samples ?? 0, "今日已入库样本"),
        card("建议总数", report.recommendations?.total ?? 0, "今日触发记录"),
      ].join("");
    }
    C.renderJson(document.getElementById("reportDetail"), report);
  }

  async function renderConfigPage() {
    const configPayload = await API.config();
    markOk(configPayload.server_time);
    const config = configPayload.config || {};
    const control = config.control || {};
    const ruleCards = [
      ["水池下限", `${control.pool_temp_low_c ?? "--"} °C`],
      ["水池上限", `${control.pool_temp_high_c ?? "--"} °C`],
      ["加塔延时", `${control.add_tower_delay_minutes ?? "--"} 分钟`],
      ["启冷机延时", `${control.start_chiller_delay_minutes ?? "--"} 分钟`],
      ["极限温差", `${control.tower_limit_approach_c ?? "--"} °C`],
      ["切冷机阈值", `${control.chiller_switch_limit_c ?? "--"} °C`],
      ["优秀出水差", `≤ ${control.tower_outlet_good_approach_c ?? "--"} °C`],
      ["不良出水差", `≥ ${control.tower_outlet_bad_approach_c ?? "--"} °C`],
      ["冷却判断", `${control.min_pool_drop_c_per_10min ?? "--"} °C / 10min`],
    ];
    document.getElementById("configRules").innerHTML = ruleCards.map(([label, value]) => `
      <div class="metric-card"><span>${C.escapeHtml(label)}</span><strong>${C.escapeHtml(value)}</strong></div>
    `).join("");
    C.renderJson(document.getElementById("configAssets"), config.assets || {});
    C.renderJson(document.getElementById("configPoints"), config.point_catalog || {});
  }

  async function renderManualEntryPage() {
    const data = await loadBase({ includeRecommendation: false });
    renderManualForm(data.points);
  }

  function renderManualForm(points) {
    const form = document.getElementById("manualSnapshotForm");
    if (!form) return;
    form.innerHTML = `
      ${MANUAL_SECTIONS.map((section) => `
        <div class="form-section">
          <h2>${C.escapeHtml(section.title)}</h2>
          <div class="form-grid">
            ${section.fields.map((field) => renderField(field, points[field.code])).join("")}
          </div>
        </div>
      `).join("")}
      <div class="form-section">
        <h2>提交信息</h2>
        <div class="form-grid">
          ${renderField({ code: "token", label: "本地口令", type: "password" })}
          ${renderField({ code: "quality", label: "数据质量", type: "quality" })}
        </div>
        <div class="field">
          <label for="manual_note">备注</label>
          <textarea id="manual_note" name="note" placeholder="例如：班组巡检手填、仪表读数、临时补录"></textarea>
        </div>
      </div>
      <div class="form-actions">
        <span id="manualEntryMessage" class="form-message">提交后会以 manual_web 来源写入数据库。</span>
        <button id="manualSubmit" class="primary-button" type="submit">提交当前快照</button>
      </div>
    `;
    form.addEventListener("submit", submitManualSnapshot);
  }

  function renderField(field, point) {
    const placeholder = point ? `当前：${C.formatValue(point)}` : "待手动录入";
    if (field.type === "status") {
      return `
        <div class="field">
          <label for="${field.code}">${C.escapeHtml(field.label)}</label>
          <select id="${field.code}" name="${field.code}">
            <option value="">不写入（${C.escapeHtml(placeholder)}）</option>
            <option value="1">运行</option>
            <option value="0">停止</option>
          </select>
        </div>
      `;
    }
    if (field.type === "mode") {
      return `
        <div class="field">
          <label for="${field.code}">${C.escapeHtml(field.label)}</label>
          <select id="${field.code}" name="${field.code}">
            <option value="">不写入（${C.escapeHtml(placeholder)}）</option>
            <option value="direct_pool">直连水池</option>
            <option value="chiller_condenser">冷冻机散热</option>
            <option value="stopped">停止</option>
          </select>
        </div>
      `;
    }
    if (field.type === "quality") {
      return `
        <div class="field">
          <label for="quality">数据质量</label>
          <select id="quality" name="quality">
            <option value="good">正常</option>
            <option value="manual_check">人工核对</option>
            <option value="estimated">估算</option>
          </select>
        </div>
      `;
    }
    return `
      <div class="field">
        <label for="${field.code}">${C.escapeHtml(field.label)}${field.suffix ? ` (${C.escapeHtml(field.suffix)})` : ""}</label>
        <input id="${field.code}" name="${field.code}" type="${field.type || "text"}" step="${field.step || "any"}" placeholder="${C.escapeHtml(placeholder)}">
      </div>
    `;
  }

  async function submitManualSnapshot(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const button = document.getElementById("manualSubmit");
    const message = document.getElementById("manualEntryMessage");
    const result = document.getElementById("manualEntryResult");
    const formData = new FormData(form);
    const points = {};
    const estimatedPoints = [];
    for (const section of MANUAL_SECTIONS) {
      for (const field of section.fields) {
        const value = formData.get(field.code);
        if (value !== null && String(value).trim() !== "") {
          points[field.code] = String(value).trim();
          if (field.estimated) estimatedPoints.push(field.code);
        }
      }
    }
    const payload = {
      token: String(formData.get("token") || ""),
      quality: String(formData.get("quality") || "good"),
      note: String(formData.get("note") || ""),
      estimated_points: estimatedPoints,
      points,
    };
    if (!payload.token) {
      message.textContent = "请输入本地口令。";
      return;
    }
    if (!Object.keys(points).length) {
      message.textContent = "至少填写一个点位。";
      return;
    }
    button.disabled = true;
    message.textContent = "正在提交...";
    try {
      const response = await API.manualSnapshot(payload);
      markOk(response.server_time);
      message.textContent = `提交成功，写入 ${response.inserted} 个点位。`;
      if (result) {
        result.className = "";
        result.innerHTML = `
          <div class="recommendation-card">
            <span class="pill pill-ok">manual_web</span>
            <h2>手动快照已入库</h2>
            <p>写入 ${response.inserted} 个点位，系统已重新生成运行建议。</p>
            <div class="recommendation-action"><strong>最新建议</strong><p>${C.escapeHtml(response.recommendation?.action || "暂无")}</p></div>
          </div>
        `;
      }
      form.reset();
    } catch (error) {
      message.textContent = error.message;
      if (result) result.innerHTML = `<div class="empty">提交失败：${C.escapeHtml(error.message)}</div>`;
    } finally {
      button.disabled = false;
    }
  }

  function towerFields(index) {
    return [
      { code: `tower_${index}_status`, label: `塔${index}状态`, type: "status" },
      { code: `tower_${index}_mode`, label: `塔${index}模式`, type: "mode" },
      { code: `tower_${index}_inlet_temp_c`, label: `塔${index}进水温度`, type: "number", step: "0.1", suffix: "°C" },
      { code: `tower_${index}_outlet_temp_c`, label: `塔${index}出水温度`, type: "number", step: "0.1", suffix: "°C" },
    ];
  }

  function card(title, value, note) {
    return `
      <article class="panel">
        <span class="eyebrow">${C.escapeHtml(title)}</span>
        <div class="metric-card" style="margin-top:18px">
          <strong>${C.escapeHtml(value)}</strong>
          <span>${C.escapeHtml(note)}</span>
        </div>
      </article>
    `;
  }

  function percent(value) {
    return typeof value === "number" ? `${(value * 100).toFixed(1)}%` : "--";
  }

  function pickPoints(points, codes, config = {}) {
    const catalog = config.point_catalog || {};
    return Object.fromEntries(
      codes
        .filter((code) => points[code] || catalog[code])
        .map((code) => [code, points[code] || missingPoint(code, catalog[code])])
    );
  }

  function missingPoint(code, meta = {}) {
    return {
      point_code: code,
      display_name: meta.display_name || code,
      value: null,
      unit: meta.unit || "",
      source: "",
      quality: "missing",
      ingested_at: "",
      raw: {},
    };
  }

  function filterAssets(assets, ids) {
    return Object.fromEntries(
      ids
        .filter((id) => assets?.[id])
        .map((id) => [id, assets[id]])
    );
  }

  function metricItem(label, point, fallback) {
    return {
      label,
      value: point ? C.formatValue(point, fallback || "缺数据") : (fallback || "缺数据"),
      note: point ? point.source || "自动采集" : "暂无点位",
    };
  }

  function renderMetricCards(el, items) {
    if (!el) return;
    el.innerHTML = metricCardsHtml(items);
  }

  function metricCardsHtml(items) {
    return items.map((item) => `
      <div class="metric-card">
        <span>${C.escapeHtml(item.label)}</span>
        <strong>${C.escapeHtml(item.value)}</strong>
        <small>${C.escapeHtml(item.note)}</small>
      </div>
    `).join("");
  }

  function renderSupplySnapshot(el, points, pumpTowerResult) {
      if (!el) return;
    
    const statusText = pumpTowerResult?.error ? "采集失败" : supplyPlcLatestPoint(points) ? "已接入" : "待采集";
    const statusNote = pumpTowerResult?.error ? pumpTowerResult.error.message : supplyPlcLatestPoint(points) ? `更新 ${shortTime(supplyPlcLatestPoint(points).ingested_at)}` : "等待水泵PLC数据";
    const status = document.getElementById("waterPlcStatus");
    if (status) {
      status.textContent = `供水PLC${statusText}`;
      status.className = `pill ${statusText === "已接入" ? "pill-ok" : statusText === "采集失败" ? "pill-danger" : "pill-muted"}`;
      status.title = statusNote;
    }
    el.innerHTML = supplySnapshotHtml(points, { status: statusText, note: statusNote });
  }

  function renderBarrelWeights(el, points) {
    if (!el) return;
    el.innerHTML = BARREL_WEIGHT_GROUPS.map((group) => `
      <article class="barrel-weight-group">
        <header>
          <div><strong>${C.escapeHtml(group.title)}</strong><small>${C.escapeHtml(group.note)}</small></div>
          <span>${group.codes.filter((code) => hasPointValue(points[code])).length}/${group.codes.length} 在线</span>
        </header>
        <div class="barrel-weight-grid">
          ${group.codes.map((code, index) => barrelWeightCard(points[code], index + 1)).join("")}
        </div>
      </article>
    `).join("");
  }

  function barrelWeightCard(point, index) {
    const available = hasPointValue(point);
    const numericValue = available ? Number(point.value) : null;
    const quality = String(point?.quality || "unknown").toLowerCase();
    const stateClass = !available ? "is-missing" : quality === "good" ? "is-good" : "is-warning";
    const valueText = Number.isFinite(numericValue) ? String(Math.round(numericValue)) : "--";
    const statusText = !available ? "等待采集" : quality === "good" ? "通信正常" : `质量 ${quality}`;
    return `
      <div class="barrel-weight-card ${C.escapeHtml(stateClass)}">
        <div class="barrel-weight-card-head"><span>${index}#料桶</span><i></i></div>
        <strong>${C.escapeHtml(valueText)}<small>kg</small></strong>
        <footer><span>${C.escapeHtml(statusText)}</span><time>${available ? C.escapeHtml(barrelUpdatedTime(point.ingested_at)) : "--"}</time></footer>
      </div>
    `;
  }

  function barrelUpdatedTime(value) {
    const text = shortTime(value);
    return text.includes(" ") ? text.split(" ").pop() : text;
  }

  function supplySnapshotHtml(points, options = {}) {
    return `
      <div class="supply-snapshot">
        <div class="supply-route-grid">
          ${supplyRoutes().map((route) => supplyRouteColumn(points, route)).join("")}
        </div>
        <div class="supply-equipment-grid">
          ${[1, 2, 3].map((index) => supplyLinkedLoopPanel(points, index)).join("")}
        </div>
      </div>
    `;
  }

  function supplyRoutes() {
    return [
      { index: 1, name: "PERT", pumps: [1, 2] },
      { index: 2, name: "PPR", pumps: [3, 4] },
      { index: 3, name: "齿轮箱", pumps: [5, 6] },
    ];
  }

  function supplyRouteColumn(points, route) {
    return `
      <article class="supply-route-card">
        <header>
          <strong>${C.escapeHtml(route.name)}</strong>
        </header>
        <div class="supply-route-pressures">
          ${supplyRouteMetric("压力设定", points[`pipeline_${route.index}_pressure_set_mpa`])}
          ${supplyRouteMetric("实际压力", points[`pipeline_${route.index}_pressure_mpa`])}
        </div>
        <div class="supply-route-pumps">
          ${route.pumps.map((index) => supplyPumpCell(points, index)).join("")}
        </div>
      </article>
    `;
  }

  function supplyRouteMetric(label, point) {
    return `
      <div class="supply-cell">
        <span>${C.escapeHtml(label)}</span>
        <strong>${C.escapeHtml(hasPointValue(point) ? C.formatValue(point) : "--")}</strong>
      </div>
    `;
  }

  function supplyPumpCell(points, index) {
    const frequency = points[`water_pump_${index}_frequency_hz`];
    const current = points[`water_pump_${index}_current_a`];
    const temp = points[`water_pump_${index}_temp_c`];
    const state = supplyPumpState(points, index);
    return `
      <div class="supply-pump-cell ${C.escapeHtml(state.className)}">
        <div class="supply-pump-title"><span>${index}#水泵</span><em>${C.escapeHtml(state.label)}</em></div>
        <strong>${C.escapeHtml(hasPointValue(frequency) ? C.formatValue(frequency) : "--")}</strong>
        <small>电流 ${C.escapeHtml(hasPointValue(current) ? C.formatValue(current) : "--")}</small>
        <small>温度 ${C.escapeHtml(hasPointValue(temp) ? C.formatValue(temp) : "--")}</small>
      </div>
    `;
  }

  function supplyPumpState(points, index) {
    const fault = Number(points[`water_pump_${index}_fault_status`]?.value || 0) > 0;
    const frequency = Number(points[`water_pump_${index}_frequency_hz`]?.value || 0);
    const current = Number(points[`water_pump_${index}_current_a`]?.value || 0);
    if (fault) return { className: "is-fault", label: "故障" };
    if (frequency > 1 || current > 0.5) return { className: "is-running", label: "运行" };
    return { className: "is-stopped", label: "停止" };
  }

  function supplyLinkedLoopPanel(points, index) {
    return `
      <article class="supply-equipment-card">
        <header>
          <div>
            <strong>${index}#关联组</strong>
            <span>冷却泵 / 冷冻泵 / 冷却塔风机</span>
          </div>
          <em>${C.escapeHtml(linkedLoopBadge(points, index))}</em>
        </header>
        <div class="supply-equipment-items">
          ${supplyEquipmentCell(points, "cooling_pump", index, `${index}#冷却泵`)}
          ${supplyEquipmentCell(points, "chilled_pump", index, `${index}#冷冻泵`)}
          ${supplyFanCell(points, index)}
        </div>
      </article>
    `;
  }

  function linkedLoopBadge(points, index) {
    const states = [
      equipmentState(points, "cooling_pump", index),
      equipmentState(points, "chilled_pump", index),
      equipmentState(points, "cooling_tower_fan", index),
    ];
    if (states.some((state) => state.label === "故障")) return "有故障";
    const running = states.filter((state) => state.label === "运行").length;
    return `${running}/3 运行`;
  }

  function supplyEquipmentCell(points, prefix, index, title) {
    const state = equipmentState(points, prefix, index);
    const pointCode = `${prefix}_${index}_frequency_hz`;
    const writePointCode = PUMP_FREQUENCY_WRITE_TARGET_CODES[pointCode];
    const frequency = points[`${prefix}_${index}_frequency_hz`];
    const setFrequency = points[`${prefix}_${index}_set_frequency_hz`];
    const current = points[`${prefix}_${index}_current_a`];
    const temp = points[`${prefix}_${index}_temp_c`];
    const targetValue = hasPointValue(setFrequency) ? setFrequency.value : frequency?.value;
    const writeButton = writePointCode ? `
      <button
        class="icon-text-button pump-frequency-write-button"
        type="button"
        data-pump-frequency-write
        data-point-code="${C.escapeHtml(writePointCode)}"
        data-label="${C.escapeHtml(`${title}给定频率`)}"
        data-current-value="${C.escapeHtml(targetValue != null ? String(targetValue) : "")}"
      >修改</button>
    ` : "";
    return `
      <div class="supply-pump-cell supply-equipment-cell ${C.escapeHtml(state.className)}">
        <div class="supply-pump-title"><span>${C.escapeHtml(title)}</span><em>${C.escapeHtml(state.label)}</em></div>
        <div class="supply-frequency-line">
          <span>运行</span>
          <strong>${C.escapeHtml(hasPointValue(frequency) ? C.formatValue(frequency) : "--")}</strong>
          ${writeButton}
        </div>
        <small>给定 ${C.escapeHtml(hasPointValue(setFrequency) ? C.formatValue(setFrequency) : "--")}</small>
        <small>电流 ${C.escapeHtml(hasPointValue(current) ? C.formatValue(current) : "--")}</small>
        <small>温度 ${C.escapeHtml(hasPointValue(temp) ? C.formatValue(temp) : "--")}</small>
      </div>
    `;
  }

  function bindPumpFrequencyWriteUi() {
    if (document.body.dataset.pumpFrequencyWriteBound === "true") return;
    document.body.dataset.pumpFrequencyWriteBound = "true";
    document.body.insertAdjacentHTML("beforeend", pumpFrequencyWriteModalHtml());
    document.addEventListener("click", (event) => {
      const button = event.target.closest("[data-pump-frequency-write]");
      if (button) {
        openPumpFrequencyWriteModal(button);
        return;
      }
      if (event.target.closest("[data-pump-frequency-close]")) closePumpFrequencyWriteModal();
    });
    const form = document.getElementById("pumpFrequencyWriteForm");
    if (form) form.addEventListener("submit", submitPumpFrequencyWrite);
  }

  function pumpFrequencyWriteModalHtml() {
    return `
      <div id="pumpFrequencyWriteModal" class="modal-backdrop" hidden>
        <div class="modal-card" role="dialog" aria-modal="true" aria-labelledby="pumpFrequencyWriteTitle">
          <div class="modal-head">
            <div>
              <span class="eyebrow">IDP Controlled Command</span>
              <h2 id="pumpFrequencyWriteTitle">提交受控调频申请</h2>
            </div>
            <button class="icon-button" type="button" data-pump-frequency-close aria-label="关闭">×</button>
          </div>
          <form id="pumpFrequencyWriteForm" class="write-form">
            <input type="hidden" id="pumpFrequencyPointCode" name="point_code">
            <input type="hidden" id="pumpFrequencyIdempotencyKey" name="idempotency_key">
            <div class="write-current">
              <span id="pumpFrequencyWriteLabel">--</span>
              <strong id="pumpFrequencyCurrentValue">--</strong>
            </div>
            <label>
              <span>目标频率 Hz</span>
              <input id="pumpFrequencyTargetValue" name="value_hz" type="number" min="20" max="100" step="0.1" required>
            </label>
            <label>
              <span>备注</span>
              <textarea id="pumpFrequencyWriteNote" name="note" placeholder="例如：现场监护人已到位，申请将1#冷却泵下调0.5 Hz" required></textarea>
            </label>
            <div id="pumpFrequencyWriteMessage" class="form-message">第一阶段只开放1#冷却泵D1200；单次最多0.5 Hz。提交后还需独立工程师审批，PLC不会立即写入。</div>
            <div class="modal-actions">
              <button class="secondary-button" type="button" data-pump-frequency-close>取消</button>
              <button id="pumpFrequencyWriteSubmit" class="primary-button" type="submit">提交审批</button>
            </div>
          </form>
        </div>
      </div>
    `;
  }

  function openPumpFrequencyWriteModal(button) {
    stopPumpFrequencyCommandTracking();
    const modal = document.getElementById("pumpFrequencyWriteModal");
    const pointCode = button.dataset.pointCode || "";
    const label = button.dataset.label || pointCode;
    const currentValue = button.dataset.currentValue || "";
    document.getElementById("pumpFrequencyPointCode").value = pointCode;
    document.getElementById("pumpFrequencyWriteLabel").textContent = label;
    document.getElementById("pumpFrequencyCurrentValue").textContent = currentValue ? `当前运行 ${Number(currentValue).toFixed(2)} Hz` : "--";
    document.getElementById("pumpFrequencyTargetValue").value = currentValue ? Number(currentValue).toFixed(1) : "";
    document.getElementById("pumpFrequencyIdempotencyKey").value = `smartops-d1200-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    document.getElementById("pumpFrequencyWriteNote").value = "";
    document.getElementById("pumpFrequencyWriteMessage").textContent = "第一阶段只开放1#冷却泵D1200；单次最多0.5 Hz。提交后还需独立工程师审批，PLC不会立即写入。";
    if (modal) modal.hidden = false;
  }

  function closePumpFrequencyWriteModal() {
    stopPumpFrequencyCommandTracking();
    const modal = document.getElementById("pumpFrequencyWriteModal");
    if (modal) modal.hidden = true;
  }

  async function submitPumpFrequencyWrite(event) {
    event.preventDefault();
    if (pumpFrequencyWriteSubmitting) return;
    const form = event.currentTarget;
    const button = document.getElementById("pumpFrequencyWriteSubmit");
    const message = document.getElementById("pumpFrequencyWriteMessage");
    const formData = new FormData(form);
    const payload = {
      point_code: String(formData.get("point_code") || ""),
      value_hz: Number(formData.get("value_hz")),
      idempotency_key: String(formData.get("idempotency_key") || ""),
      note: String(formData.get("note") || ""),
    };
    if (!payload.point_code || !WRITABLE_PUMP_FREQUENCY_CODES.has(payload.point_code)) {
      message.textContent = "该点位不允许写入。";
      return;
    }
    if (!Number.isFinite(payload.value_hz) || payload.value_hz < 20 || payload.value_hz > 100) {
      message.textContent = "目标频率必须在 20.0-100.0 Hz。";
      return;
    }
    if (!payload.note.trim()) {
      message.textContent = "请填写调整原因和现场情况。";
      return;
    }
    pumpFrequencyWriteSubmitting = true;
    button.disabled = true;
    message.textContent = "正在向IDP提交命令，PLC此时不会写入...";
    try {
      const response = await API.pumpFrequencyWrite(payload);
      markOk(response.server_time);
      const command = response.command || {};
      const shortId = String(command.command_id || "").slice(0, 8);
      message.textContent = `命令 ${shortId} 已提交，状态：${command.status || "VALIDATED"}。等待独立工程师审批，PLC尚未写入。`;
      if (command.command_id) trackPumpFrequencyCommand(command.command_id);
    } catch (error) {
      message.textContent = error.message;
    } finally {
      pumpFrequencyWriteSubmitting = false;
      button.disabled = false;
    }
  }

  let pumpFrequencyCommandPollTimer = null;

  const PUMP_COMMAND_STATUS_LABELS = {
    VALIDATED: "已校验，等待独立工程师审批；PLC未写入",
    APPROVED: "已独立批准，等待当前Leader Edge领取；PLC未写入",
    DISPATCHED: "Edge已领取，正在检查联锁、写入并读回",
    VERIFIED: "回读已验证，设备值与目标一致",
    FAILED: "执行失败，请根据结果说明排查",
    VERIFY_FAILED: "写后回读不一致，必须现场处理",
    EXECUTION_UNKNOWN: "执行结果未知，禁止自动重试，必须现场对账",
    REJECTED: "Edge安全策略或联锁拒绝执行",
    EXPIRED: "命令已过期，未写入PLC",
    CANCELLED: "命令已取消，未写入PLC",
  };
  const PUMP_COMMAND_TERMINAL = new Set([
    "VERIFIED", "FAILED", "VERIFY_FAILED", "EXECUTION_UNKNOWN",
    "REJECTED", "EXPIRED", "CANCELLED",
  ]);

  function stopPumpFrequencyCommandTracking() {
    if (pumpFrequencyCommandPollTimer !== null) window.clearTimeout(pumpFrequencyCommandPollTimer);
    pumpFrequencyCommandPollTimer = null;
  }

  async function trackPumpFrequencyCommand(commandId) {
    stopPumpFrequencyCommandTracking();
    const message = document.getElementById("pumpFrequencyWriteMessage");
    try {
      const response = await API.deviceCommand(commandId);
      const command = response.command || {};
      const status = String(command.status || "");
      const shortId = String(commandId).slice(0, 8);
      const result = command.result || {};
      const label = PUMP_COMMAND_STATUS_LABELS[status] || `当前状态：${status || "UNKNOWN"}`;
      const readback = result.readback_value;
      message.textContent = `命令 ${shortId}：${label}${readback === null || readback === undefined ? "" : `；回读 ${readback} Hz`}。`;
      if (PUMP_COMMAND_TERMINAL.has(status)) return;
    } catch (error) {
      message.textContent = `命令已提交，暂时无法查询最新状态：${error.message}`;
    }
    pumpFrequencyCommandPollTimer = window.setTimeout(
      () => trackPumpFrequencyCommand(commandId),
      3000,
    );
  }

  async function refreshWaterPageFromLatest(pointsOverride, options = {}) {
    const data = pointsOverride ? { points: pointsOverride, config: (await API.config()).config || {} } : await loadBase({ includeRecommendation: false });
    if (options.forcePumpTower) {
      const pumpTowerResult = await API.pumpTowerLatest(true);
      data.points = pumpTowerResult.points || data.points;
    }
    renderSupplySnapshot(document.getElementById("waterMetrics"), data.points, null);
    renderPumpGroups(document.getElementById("waterPumpGroups"), C.workshopPumpGroups(data.config, data.points));
    renderPumpTowerGroupedPanels(document.getElementById("pumpTowerGroupedPanels"), data.points);
    renderReturnCards(document.getElementById("waterReturnCards"), data.config, data.points);
    C.renderPointTable(document.getElementById("waterPointTable"), pickPoints(data.points, WATER_POINT_CODES, data.config));
  }

  function supplyFanCell(points, index) {
    const state = equipmentState(points, "cooling_tower_fan", index);
    const current = points[`cooling_tower_fan_${index}_current_a`];
    return `
      <div class="supply-pump-cell supply-equipment-cell ${C.escapeHtml(state.className)}">
        <div class="supply-pump-title"><span>风机${index}</span><em>${C.escapeHtml(state.label)}</em></div>
        <strong>${C.escapeHtml(fixedFanFrequencyText(points, index))}</strong>
        <small>电流 ${C.escapeHtml(hasPointValue(current) ? C.formatValue(current) : "--")}</small>
      </div>
    `;
  }

  function fixedFanFrequencyText(points, index) {
    const state = equipmentState(points, "cooling_tower_fan", index);
    if (state.label === "故障") return "50.00 Hz";
    return state.label === "运行" ? "50.00 Hz" : "0.00 Hz";
  }

  function equipmentState(points, prefix, index) {
    const fault = Number(points[`${prefix}_${index}_fault_status`]?.value || 0) > 0;
    const status = points[`${prefix}_${index}_status`];
    const frequency = Number(points[`${prefix}_${index}_frequency_hz`]?.value || 0);
    const current = Number(points[`${prefix}_${index}_current_a`]?.value || 0);
    if (fault) return { className: "is-fault", label: "故障" };
    if (hasPointValue(status)) return Number(status.value) > 0 ? { className: "is-running", label: "运行" } : { className: "is-stopped", label: "停止" };
    if (frequency > 1 || current > 0.5) return { className: "is-running", label: "运行" };
    return { className: "is-stopped", label: "停止" };
  }

  function supplyPlcLatestPoint(points) {
    return points.water_pump_2_frequency_hz || points.pipeline_1_pressure_mpa || points.pipeline_1_pressure_set_mpa;
  }

  function pumpTowerMetricItems(points, pumpTowerResult) {
    const latestPoint = points.water_pump_2_frequency_hz || points.cooling_pump_1_frequency_hz || points.pipeline_1_pressure_mpa;
    return [
      {
        label: "PLC采集",
        value: pumpTowerResult?.error ? "采集失败" : latestPoint ? "已接入" : "待采集",
        note: pumpTowerResult?.error ? pumpTowerResult.error.message : latestPoint ? `更新 ${shortTime(latestPoint.ingested_at)}` : "等待水泵PLC数据",
      },
      {
        label: "水泵运行",
        value: runningCountText(points, "water_pump", 6),
        note: faultCountText(points, "water_pump", 6),
      },
      {
        label: "冷却泵运行",
        value: runningCountText(points, "cooling_pump", 3),
        note: faultCountText(points, "cooling_pump", 3),
      },
      {
        label: "冷冻泵运行",
        value: runningCountText(points, "chilled_pump", 3),
        note: faultCountText(points, "chilled_pump", 3),
      },
      {
        label: "冷却塔风机",
        value: runningCountText(points, "cooling_tower_fan", 3),
        note: faultCountText(points, "cooling_tower_fan", 3),
      },
      {
        label: "管道压力",
        value: compactValues(points, ["pipeline_1_pressure_mpa", "pipeline_2_pressure_mpa", "pipeline_3_pressure_mpa"]),
        note: "反馈值 1 / 2 / 3 路",
      },
      {
        label: "压力设定",
        value: compactValues(points, ["pipeline_1_pressure_set_mpa", "pipeline_2_pressure_set_mpa", "pipeline_3_pressure_set_mpa"]),
        note: "设定值 1 / 2 / 3 路",
      },
      {
        label: "入口温度",
        value: compactValues(points, ["pump_tower_inlet_1_temp_c", "pump_tower_inlet_2_temp_c", "pump_tower_inlet_3_temp_c"]),
        note: "1 / 2 / 3 路",
      },
      {
        label: "回水温度",
        value: compactValues(points, ["pump_tower_return_1_temp_c", "pump_tower_return_2_temp_c", "pump_tower_return_3_temp_c"]),
        note: "1 / 2 / 3 路",
      },
      {
        label: "2#水泵",
        value: pumpSummary(points, "water_pump", 2),
        note: "频率 / 电流",
      },
      {
        label: "1#冷却泵",
        value: pumpSummary(points, "cooling_pump", 1),
        note: "频率 / 电流",
      },
    ];
  }

  function renderPumpTowerGroupedPanels(el, points) {
    if (!el) return;
    el.innerHTML = [
      pumpGroupPanel(points, "水泵", "water_pump", 6),
      linkedLoopGroupPanel(points, 1),
      linkedLoopGroupPanel(points, 2),
      linkedLoopGroupPanel(points, 3),
      pumpTowerGroup("管道与温度", "压力反馈、压力设定、入口温度、回水温度", [
        ["管道1压力反馈", points.pipeline_1_pressure_mpa],
        ["管道1压力设定", points.pipeline_1_pressure_set_mpa],
        ["管道2压力反馈", points.pipeline_2_pressure_mpa],
        ["管道2压力设定", points.pipeline_2_pressure_set_mpa],
        ["管道3压力反馈", points.pipeline_3_pressure_mpa],
        ["管道3压力设定", points.pipeline_3_pressure_set_mpa],
        ["入口1温度", points.pump_tower_inlet_1_temp_c],
        ["入口2温度", points.pump_tower_inlet_2_temp_c],
        ["入口3温度", points.pump_tower_inlet_3_temp_c],
        ["回水1温度", points.pump_tower_return_1_temp_c],
        ["回水2温度", points.pump_tower_return_2_temp_c],
        ["回水3温度", points.pump_tower_return_3_temp_c],
      ]),
    ].join("");
  }

  function pumpGroupPanel(points, title, prefix, count) {
    const rows = [];
    for (let index = 1; index <= count; index += 1) {
      rows.push([`${index}#状态`, points[`${prefix}_${index}_status`]]);
      rows.push([`${index}#故障`, points[`${prefix}_${index}_fault_status`], faultStatusText(points[`${prefix}_${index}_fault_status`])]);
      rows.push([`${index}#温度`, points[`${prefix}_${index}_temp_c`]]);
      rows.push([`${index}#运行频率`, points[`${prefix}_${index}_frequency_hz`]]);
      if (points[`${prefix}_${index}_set_frequency_hz`]) rows.push([`${index}#给定频率`, points[`${prefix}_${index}_set_frequency_hz`]]);
      rows.push([`${index}#电流`, points[`${prefix}_${index}_current_a`]]);
      rows.push([`${index}#故障码`, points[`${prefix}_${index}_fault_code`]]);
    }
    return pumpTowerGroup(title, `频率、电流、温度、故障码 · ${faultCountText(points, prefix, count)}`, rows);
  }

  function linkedLoopGroupPanel(points, index) {
    const rows = [
      [`${index}#冷却泵状态`, points[`cooling_pump_${index}_status`]],
      [`${index}#冷却泵故障`, points[`cooling_pump_${index}_fault_status`], faultStatusText(points[`cooling_pump_${index}_fault_status`])],
      [`${index}#冷却泵温度`, points[`cooling_pump_${index}_temp_c`]],
      [`${index}#冷却泵运行频率`, points[`cooling_pump_${index}_frequency_hz`]],
      [`${index}#冷却泵给定频率`, points[`cooling_pump_${index}_set_frequency_hz`]],
      [`${index}#冷却泵电流`, points[`cooling_pump_${index}_current_a`]],
      [`${index}#冷却泵故障码`, points[`cooling_pump_${index}_fault_code`]],
      [`${index}#冷冻泵状态`, points[`chilled_pump_${index}_status`]],
      [`${index}#冷冻泵故障`, points[`chilled_pump_${index}_fault_status`], faultStatusText(points[`chilled_pump_${index}_fault_status`])],
      [`${index}#冷冻泵温度`, points[`chilled_pump_${index}_temp_c`]],
      [`${index}#冷冻泵运行频率`, points[`chilled_pump_${index}_frequency_hz`]],
      [`${index}#冷冻泵给定频率`, points[`chilled_pump_${index}_set_frequency_hz`]],
      [`${index}#冷冻泵电流`, points[`chilled_pump_${index}_current_a`]],
      [`${index}#冷冻泵故障码`, points[`chilled_pump_${index}_fault_code`]],
      [`风机${index}状态`, points[`cooling_tower_fan_${index}_status`]],
      [`风机${index}故障`, points[`cooling_tower_fan_${index}_fault_status`], faultStatusText(points[`cooling_tower_fan_${index}_fault_status`])],
      [`风机${index}频率`, { source: "固定工频", raw: { address: "固定工频", data_type: "DERIVED" } }, fixedFanFrequencyText(points, index)],
      [`风机${index}电流`, points[`cooling_tower_fan_${index}_current_a`]],
    ];
    return pumpTowerGroup(`${index}#关联组`, `冷却泵、冷冻泵、冷却塔风机 · ${linkedLoopBadge(points, index)}`, rows);
  }

  function pumpTowerGroup(title, note, rows, open = false) {
    const hasFault = rows.some(([, point]) => point?.raw?.kind === "fault_status" && Number(point.value) > 0);
    return `
      <details class="chiller-group ${hasFault ? "trend-danger" : ""}" ${open ? "open" : ""}>
        <summary>
          <span><strong>${C.escapeHtml(title)}</strong><small>${C.escapeHtml(note)}</small></span>
          <span class="pill pill-muted">展开</span>
        </summary>
        <div class="chiller-readout-grid">
          ${rows.map(([label, point, override]) => pumpTowerReadout(label, point, override)).join("")}
        </div>
      </details>
    `;
  }

  function pumpTowerReadout(label, point, override) {
    const hasValue = override || hasPointValue(point);
    const address = point?.raw?.address ? `${point.raw.address}` : point?.source || "待采集";
    const dataType = point?.raw?.data_type ? ` · ${point.raw.data_type}` : "";
    return `
      <div class="chiller-readout ${hasValue ? "" : "is-missing"}">
        <span>${C.escapeHtml(label)}</span>
        <strong>${C.escapeHtml(override || pumpTowerFormatValue(point))}</strong>
        <small>${C.escapeHtml(`${address}${dataType}`)}</small>
      </div>
    `;
  }

  function pumpTowerFormatValue(point) {
    if (!hasPointValue(point)) return "待采集";
    if (point.raw?.kind === "fault_status") return faultStatusText(point);
    return C.formatValue(point, "待采集");
  }

  function runningCountText(points, prefix, count) {
    const available = Array.from({ length: count }, (_, index) => points[`${prefix}_${index + 1}_status`]).filter(hasPointValue);
    if (!available.length) return "待采集";
    const running = available.filter((point) => Number(point.value) > 0).length;
    return `${running}/${count} 运行`;
  }

  function faultCountText(points, prefix, count) {
    const available = Array.from({ length: count }, (_, index) => points[`${prefix}_${index + 1}_fault_status`]).filter(hasPointValue);
    if (!available.length) return "故障状态待采集";
    const fault = available.filter((point) => Number(point.value) > 0).length;
    return fault > 0 ? `${fault} 个故障` : "无故障";
  }

  function faultStatusText(point) {
    if (!hasPointValue(point)) return "待采集";
    return Number(point.value) > 0 ? "故障" : "正常";
  }

  function pumpSummary(points, prefix, index) {
    const frequency = points[`${prefix}_${index}_frequency_hz`];
    const current = points[`${prefix}_${index}_current_a`];
    if (!hasPointValue(frequency) && !hasPointValue(current)) return "待采集";
    return `${hasPointValue(frequency) ? C.formatValue(frequency) : "--"} / ${hasPointValue(current) ? C.formatValue(current) : "--"}`;
  }

  function compactValues(points, codes) {
    const values = codes.map((code) => hasPointValue(points[code]) ? C.formatValue(points[code]) : "--");
    return values.every((value) => value === "--") ? "待采集" : values.join(" / ");
  }

  function chillerMetricItems(points, plcResult) {
    const latestPoint = points.chiller_sample_temp_c || points.chiller_chilled_outlet_temp_c;
    const alarms = chillerAlarmRows(points);
    return [
      {
        label: "PLC采集",
        value: plcResult?.error ? "采集失败" : latestPoint ? "已接入" : "待采集",
        note: plcResult?.error ? plcResult.error.message : latestPoint ? `更新 ${shortTime(latestPoint.ingested_at)}` : "等待 PLC 数据",
      },
      metricItem("当前温度 PV", points.chiller_sample_temp_c, "待采集"),
      metricItem("设定温度 SV", points.chiller_set_temp_c, "待采集"),
      metricItem("冷冻出水", points.chiller_chilled_outlet_temp_c, "待采集"),
      metricItem("冷冻进水", points.chiller_chilled_inlet_temp_c, "待采集"),
      metricItem("冷却出水", points.chiller_cooling_outlet_temp_c, "待采集"),
      metricItem("冷却进水", points.chiller_cooling_inlet_temp_c, "待采集"),
      {
        label: "1#压缩机",
        value: compressorSummary(points, 1),
        note: "运行频率 / 电流",
      },
      {
        label: "2#压缩机",
        value: compressorSummary(points, 2),
        note: "运行频率 / 电流",
      },
      {
        label: "报警总览",
        value: alarms.some((row) => row.active) ? "有报警" : "无报警",
        note: alarms.some((row) => row.active) ? alarms.filter((row) => row.active).map((row) => row.label).join("、") : "报警字均为 0",
      },
    ];
  }

  function renderChillerSnapshot(el, points, plcResult) {
    if (!el) return;
    const latestPoint = chillerPlcLatestPoint(points);
    const statusText = plcResult?.error ? "采集失败" : latestPoint ? "已接入" : "待采集";
    const statusNote = plcResult?.error ? plcResult.error.message : latestPoint ? `更新 ${shortTime(latestPoint.ingested_at)}` : "等待冷冻机 PLC 数据";
    const status = document.getElementById("chillerPlcStatus");
    if (status) {
      status.textContent = `冷冻PLC${statusText}`;
      status.className = `pill ${statusText === "已接入" ? "pill-ok" : statusText === "采集失败" ? "pill-danger" : "pill-muted"}`;
      status.title = statusNote;
    }
    el.innerHTML = `
      <div class="chiller-snapshot">
        <div class="chiller-main-grid">
          ${chillerControlCard(points)}
          ${chillerWaterCard(points)}
          ${chillerCompressorCard(points, 1)}
          ${chillerCompressorCard(points, 2)}
        </div>
        ${chillerAlarmStrip(points)}
      </div>
    `;
  }

  function renderChillerHealthDetails(el, points) {
    if (!el) return;
    el.innerHTML = chillerHealthCard(points);
  }

  function chillerHealthCard(points) {
    const health = chillerHealthAssessment(points);
    return `
      <article class="chiller-health-card ${C.escapeHtml(health.className)}">
        <header>
          <div>
            <span class="eyebrow">Manual Based Health</span>
            <h2>说明书健康判定</h2>
          </div>
          <strong>${C.escapeHtml(health.scoreText)}</strong>
        </header>
        <div class="chiller-health-body">
          <div class="chiller-health-verdict">
            <span>${C.escapeHtml(health.level)}</span>
            <p>${C.escapeHtml(health.summary)}</p>
          </div>
          <div class="chiller-health-rules">
            ${health.rules.map((rule) => `
              <div class="chiller-health-rule ${C.escapeHtml(rule.state)}">
                <span>${C.escapeHtml(rule.label)}</span>
                <strong>${C.escapeHtml(rule.value)}</strong>
                <small>${C.escapeHtml(rule.note)}</small>
              </div>
            `).join("")}
          </div>
        </div>
      </article>
    `;
  }

  function chillerHealthAssessment(points) {
    const deductions = [];
    const rules = [
      chillerTemperatureHealth(points, deductions),
      chillerAlarmHealth(points, deductions),
      chillerCompressorHealth(points, 1, deductions),
      chillerCompressorHealth(points, 2, deductions),
      chillerWaterDeltaHealth(points, deductions),
    ];
    const score = Math.max(0, 100 - deductions.reduce((sum, item) => sum + item.points, 0));
    const level = score >= 85 ? "健康" : score >= 65 ? "关注" : score >= 40 ? "异常" : "危险";
    const className = score >= 85 ? "is-good" : score >= 65 ? "is-watch" : score >= 40 ? "is-bad" : "is-danger";
    const topIssues = deductions
      .filter((item) => item.points > 0)
      .sort((a, b) => b.points - a.points)
      .slice(0, 2)
      .map((item) => item.reason);
    return {
      score,
      scoreText: `${score}分`,
      level,
      className,
      summary: topIssues.length ? topIssues.join("；") : "按说明书温控区间、压力范围和报警字判断，当前没有明显异常。",
      rules,
    };
  }

  function chillerTemperatureHealth(points, deductions) {
    const pv = pointNumber(points.chiller_sample_temp_c);
    const sv = pointNumber(points.chiller_set_temp_c);
    if (pv === null || sv === null) {
      deductions.push({ points: 8, reason: "温控 PV/SV 缺失" });
      return { label: "温控区间", value: "待采集", note: "需要当前温度和设定温度", state: "is-watch" };
    }
    const delta = pv - sv;
    if (delta >= 1) {
      return { label: "温控区间", value: "加载区", note: `PV 比 SV 高 ${delta.toFixed(1)}°C，说明书对应增加负载`, state: "is-watch" };
    }
    if (delta >= 0) {
      return { label: "温控区间", value: "保持区", note: `PV-SV ${delta.toFixed(1)}°C，处于说明书保持区`, state: "is-good" };
    }
    if (delta <= -3) {
      deductions.push({ points: 35, reason: "水温显著低于设定，接近急停卸载逻辑" });
      return { label: "温控区间", value: "急停区", note: `PV 比 SV 低 ${Math.abs(delta).toFixed(1)}°C，说明书要求卸载压机`, state: "is-danger" };
    }
    if (delta <= -1) {
      deductions.push({ points: 18, reason: "水温低于设定较多，应进入卸载" });
      return { label: "温控区间", value: "卸载区", note: `PV 比 SV 低 ${Math.abs(delta).toFixed(1)}°C，应减少负载`, state: "is-bad" };
    }
    deductions.push({ points: 5, reason: "水温略低于设定，关注卸载状态" });
    return { label: "温控区间", value: "轻微卸载", note: `PV-SV ${delta.toFixed(1)}°C`, state: "is-watch" };
  }

  function chillerAlarmHealth(points, deductions) {
    const active = chillerAlarmRows(points).filter((row) => row.active);
    if (active.length) {
      deductions.push({ points: 50, reason: `${active.length} 个报警字非零` });
      return { label: "报警状态", value: "有报警", note: active.map((row) => row.label).join("、"), state: "is-danger" };
    }
    return { label: "报警状态", value: "无报警", note: "报警字均为 0", state: "is-good" };
  }

  function chillerCompressorHealth(points, index, deductions) {
    const running = chillerCompressorState(points, index).label === "运行";
    const high = pointNumber(points[`chiller_${index}_high_pressure_bar`]);
    const low = pointNumber(points[`chiller_${index}_low_pressure_bar`]);
    const frequency = pointNumber(points[`chiller_${index}_running_frequency_hz`]);
    if (high === null || low === null) {
      deductions.push({ points: 8, reason: `${index}#压缩机压力缺失` });
      return { label: `${index}#压缩机`, value: "压力待采集", note: "需要高压、低压数据", state: "is-watch" };
    }
    const diff = high - low;
    if (!running) {
      return { label: `${index}#压缩机`, value: "停机", note: `高低压差 ${diff.toFixed(1)}bar，停机平衡不误报`, state: "is-good" };
    }
    if (high > 19.5) {
      deductions.push({ points: 35, reason: `${index}#高压超过说明书上限` });
      return { label: `${index}#压缩机`, value: "高压危险", note: `${high.toFixed(1)}bar > 19.5bar，应检查冷却水和冷凝器`, state: "is-danger" };
    }
    if (low < 2) {
      deductions.push({ points: 35, reason: `${index}#低压低于说明书下限` });
      return { label: `${index}#压缩机`, value: "低压危险", note: `${low.toFixed(1)}bar < 2.0bar，应检查冷媒和水流`, state: "is-danger" };
    }
    if (diff < 2) {
      deductions.push({ points: 30, reason: `${index}#运行时高低压压差过小` });
      return { label: `${index}#压缩机`, value: "压差异常", note: `运行时压差仅 ${diff.toFixed(1)}bar，说明书提示需关注压缩机本体`, state: "is-danger" };
    }
    if (high < 12.5 || high > 15 || low < 3.1 || low > 4.5) {
      deductions.push({ points: 12, reason: `${index}#压力偏离说明书最佳范围` });
      return { label: `${index}#压缩机`, value: "压力关注", note: `高压 ${high.toFixed(1)}bar，低压 ${low.toFixed(1)}bar，频率 ${frequency !== null ? frequency.toFixed(1) : "--"}Hz`, state: "is-watch" };
    }
    return { label: `${index}#压缩机`, value: "压力正常", note: `高压 ${high.toFixed(1)}bar，低压 ${low.toFixed(1)}bar`, state: "is-good" };
  }

  function chillerWaterDeltaHealth(points, deductions) {
    const chilledIn = pointNumber(points.chiller_chilled_inlet_temp_c);
    const chilledOut = pointNumber(points.chiller_chilled_outlet_temp_c);
    const coolingIn = pointNumber(points.chiller_cooling_inlet_temp_c);
    const coolingOut = pointNumber(points.chiller_cooling_outlet_temp_c);
    const anyRunning = [1, 2].some((index) => chillerCompressorState(points, index).label === "运行");
    if (chilledIn === null || chilledOut === null || coolingIn === null || coolingOut === null) {
      deductions.push({ points: 6, reason: "水路温度缺失" });
      return { label: "水路换热", value: "待采集", note: "需要冷冻/冷却进出水温度", state: "is-watch" };
    }
    const chilledDelta = chilledIn - chilledOut;
    const coolingDelta = coolingOut - coolingIn;
    if (anyRunning && chilledDelta < 0.5) {
      deductions.push({ points: 18, reason: "压缩机运行但冷冻水温差不足" });
      return { label: "水路换热", value: "换热偏弱", note: `冷冻水温差 ${chilledDelta.toFixed(1)}°C，冷却水温差 ${coolingDelta.toFixed(1)}°C`, state: "is-bad" };
    }
    if (anyRunning && coolingDelta > 8) {
      deductions.push({ points: 10, reason: "冷却水温升偏大，关注冷却塔和水流" });
      return { label: "水路换热", value: "冷却侧关注", note: `冷却水温差 ${coolingDelta.toFixed(1)}°C`, state: "is-watch" };
    }
    return { label: "水路换热", value: anyRunning ? "有效" : "待机", note: `冷冻水 ${chilledDelta.toFixed(1)}°C / 冷却水 ${coolingDelta.toFixed(1)}°C`, state: "is-good" };
  }

  function chillerPlcLatestPoint(points) {
    return points.chiller_sample_temp_c
      || points.chiller_set_temp_c
      || points.chiller_chilled_outlet_temp_c
      || points.chiller_1_running_frequency_hz
      || points.chiller_2_running_frequency_hz;
  }

  function chillerControlCard(points) {
    const pv = points.chiller_sample_temp_c;
    const sv = points.chiller_set_temp_c;
    const delta = pointNumber(pv) !== null && pointNumber(sv) !== null ? `${(pointNumber(pv) - pointNumber(sv)).toFixed(1)} °C` : "--";
    return `
      <article class="chiller-logic-card chiller-control-card">
        <header>
          <span>温度控制</span>
          <strong>PV / SV</strong>
        </header>
        <div class="chiller-hero-pair">
          ${chillerHeroMetric("当前温度", pv)}
          ${chillerHeroMetric("设定温度", sv)}
        </div>
        <div class="chiller-mini-row">
          <span>偏差</span>
          <strong>${C.escapeHtml(delta)}</strong>
        </div>
      </article>
    `;
  }

  function chillerWaterCard(points) {
    return `
      <article class="chiller-logic-card">
        <header>
          <span>水路温度</span>
          <strong>进出水</strong>
        </header>
        <div class="chiller-pair-stack">
          ${chillerPairMetric("冷冻水", points.chiller_chilled_outlet_temp_c, "出水", points.chiller_chilled_inlet_temp_c, "进水")}
          ${chillerPairMetric("冷却水", points.chiller_cooling_outlet_temp_c, "出水", points.chiller_cooling_inlet_temp_c, "进水")}
        </div>
      </article>
    `;
  }

  function chillerCompressorCard(points, index) {
    const state = chillerCompressorState(points, index);
    return `
      <article class="chiller-logic-card chiller-compressor-card ${C.escapeHtml(state.className)}">
        <header>
          <span>${index}#压缩机</span>
          <em>${C.escapeHtml(state.label)}</em>
        </header>
        <div class="chiller-pair-stack">
          ${chillerPairMetric("运行负载", points[`chiller_${index}_running_frequency_hz`], "频率", points[`chiller_${index}_compressor_current_a`], "电流")}
          ${chillerPairMetric("压力", points[`chiller_${index}_high_pressure_bar`], "高压", points[`chiller_${index}_low_pressure_bar`], "低压")}
          ${chillerPairMetric("温度", points[`chiller_${index}_discharge_temp_c`], "排气", points[`chiller_${index}_suction_temp_c`], "吸气")}
        </div>
        <div class="chiller-mini-row">
          <span>设定频率</span>
          <strong>${C.escapeHtml(pointText(points[`chiller_${index}_set_frequency_hz`]))}</strong>
        </div>
      </article>
    `;
  }

  function chillerAlarmStrip(points) {
    const alarms = chillerAlarmRows(points);
    const active = alarms.filter((row) => row.active);
    const statusClass = active.length ? "is-alarm" : "is-normal";
    const statusText = active.length ? "有报警" : "无报警";
    const note = active.length ? active.map((row) => row.label).join("、") : "报警字均为 0";
    return `
      <div class="chiller-alarm-strip ${statusClass}">
        <div>
          <span>报警总览</span>
          <strong>${C.escapeHtml(statusText)}</strong>
        </div>
        <small>${C.escapeHtml(note)}</small>
      </div>
    `;
  }

  function chillerHeroMetric(label, point) {
    return `
      <div class="chiller-hero-metric">
        <span>${C.escapeHtml(label)}</span>
        <strong>${C.escapeHtml(pointText(point))}</strong>
      </div>
    `;
  }

  function chillerPairMetric(title, leftPoint, leftLabel, rightPoint, rightLabel) {
    return `
      <div class="chiller-pair-metric">
        <span>${C.escapeHtml(title)}</span>
        <div>
          <strong>${C.escapeHtml(pointText(leftPoint))}<small>${C.escapeHtml(leftLabel)}</small></strong>
          <strong>${C.escapeHtml(pointText(rightPoint))}<small>${C.escapeHtml(rightLabel)}</small></strong>
        </div>
      </div>
    `;
  }

  function chillerCompressorState(points, index) {
    const frequency = pointNumber(points[`chiller_${index}_running_frequency_hz`]);
    const current = pointNumber(points[`chiller_${index}_compressor_current_a`]);
    if (frequency === null && current === null) return { label: "待采集", className: "is-missing" };
    if ((frequency ?? 0) > 1 || (current ?? 0) > 0.5) return { label: "运行", className: "is-running" };
    return { label: "停止", className: "is-stopped" };
  }

  function pointText(point, fallback = "--") {
    return hasPointValue(point) ? C.formatValue(point) : fallback;
  }

  function pointNumber(point) {
    if (!hasPointValue(point)) return null;
    const value = Number(point.value);
    return Number.isFinite(value) ? value : null;
  }

  function renderChillerGroupedPanels(el, points) {
    if (!el) return;
    el.innerHTML = [
      chillerGroup("运行总览", "PV/SV、水路温度与压缩机摘要", [
        ["当前温度 PV", points.chiller_sample_temp_c],
        ["设定温度 SV", points.chiller_set_temp_c],
        ["冷冻出水", points.chiller_chilled_outlet_temp_c],
        ["冷冻进水", points.chiller_chilled_inlet_temp_c],
        ["冷却出水", points.chiller_cooling_outlet_temp_c],
        ["冷却进水", points.chiller_cooling_inlet_temp_c],
        ["1#运行", null, compressorSummary(points, 1)],
        ["2#运行", null, compressorSummary(points, 2)],
      ], true),
      compressorGroup(points, 1),
      compressorGroup(points, 2),
      chillerAlarmGroup(points),
    ].join("");
  }

  function compressorGroup(points, index) {
    return chillerGroup(`${index}#压缩机`, "压力、温度、频率、电流与膨胀阀", [
      ["高压压力", points[`chiller_${index}_high_pressure_bar`]],
      ["低压压力", points[`chiller_${index}_low_pressure_bar`]],
      ["排气温度", points[`chiller_${index}_discharge_temp_c`]],
      ["吸气温度", points[`chiller_${index}_suction_temp_c`]],
      ["防冻温度", points[`chiller_${index}_antifreeze_temp_c`]],
      ["设定频率", points[`chiller_${index}_set_frequency_hz`]],
      ["运行频率", points[`chiller_${index}_running_frequency_hz`]],
      ["压缩机电流", points[`chiller_${index}_compressor_current_a`]],
      ["膨胀阀开度", points[`chiller_${index}_expansion_valve_opening`]],
    ]);
  }

  function chillerAlarmGroup(points) {
    const alarms = chillerAlarmRows(points);
    const active = alarms.filter((row) => row.active);
    const rows = [
      ["远控近控", points.plc_chiller_remote_local],
      ["启动停止命令", points.plc_chiller_start_stop_cmd],
      ["报警复位命令", points.plc_chiller_alarm_reset_cmd],
      ["状态字1", points.plc_chiller_status_word_1],
      ["状态字2", points.plc_chiller_status_word_2],
      ...alarms.map((row) => [row.label, row.point, row.bits ? `bit=${row.bits}` : null]),
    ];
    return chillerGroup(
      "报警与状态",
      active.length ? `${active.length} 个报警字非零` : "报警字均为 0",
      rows,
      false,
      active.length ? "trend-danger" : ""
    );
  }

  function chillerGroup(title, note, rows, open = false, state = "") {
    return `
      <details class="chiller-group ${state}" ${open ? "open" : ""}>
        <summary>
          <span><strong>${C.escapeHtml(title)}</strong><small>${C.escapeHtml(note)}</small></span>
          <span class="pill pill-muted">展开</span>
        </summary>
        <div class="chiller-readout-grid">
          ${rows.map(([label, point, override]) => chillerReadout(label, point, override)).join("")}
        </div>
      </details>
    `;
  }

  function chillerReadout(label, point, override) {
    const hasValue = override || hasPointValue(point);
    const rawNote = point?.raw?.bits ? `bit=${point.raw.bits}` : point?.source || "待采集";
    return `
      <div class="chiller-readout ${hasValue ? "" : "is-missing"}">
        <span>${C.escapeHtml(label)}</span>
        <strong>${C.escapeHtml(override || (point ? C.formatValue(point, "待采集") : "待采集"))}</strong>
        <small>${C.escapeHtml(rawNote)}</small>
      </div>
    `;
  }

  function compressorSummary(points, index) {
    const frequency = points[`chiller_${index}_running_frequency_hz`];
    const current = points[`chiller_${index}_compressor_current_a`];
    if (!hasPointValue(frequency) && !hasPointValue(current)) return "待采集";
    return `${hasPointValue(frequency) ? C.formatValue(frequency) : "--"} / ${hasPointValue(current) ? C.formatValue(current) : "--"}`;
  }

  function chillerAlarmRows(points) {
    return Array.from({ length: 7 }, (_, index) => {
      const code = `plc_chiller_alarm_word_${index + 1}`;
      const point = points[code];
      const value = Number(point?.value);
      return {
        label: `报警字${index + 1}`,
        point,
        bits: point?.raw?.bits,
        active: Number.isFinite(value) && value !== 0,
      };
    });
  }

  function hasPointValue(point) {
    return Boolean(point && point.value !== null && point.value !== undefined && point.value !== "");
  }

  function shortTime(value) {
    if (!value) return "待采集";
    return String(value).replace("T", " ").replace("Z", "");
  }

  function renderPumpGroups(el, groups) {
    if (!el) return;
    if (!groups.length) {
      el.innerHTML = `<div class="empty">暂无供水泵组配置</div>`;
      return;
    }
    el.innerHTML = groups.map((group) => `
      <article class="pump-group-card ${group.hasMissing ? "pump-pending" : group.hasRunning ? "pump-running" : "pump-stopped"}">
        <div>
          <span>${C.escapeHtml(group.name)}</span>
          <strong>一用一备</strong>
          <small>${C.escapeHtml(group.summary)}</small>
        </div>
        <div class="pump-pair">
          ${group.pumps.map((pump) => `
            <div class="pump-chip pump-${C.escapeHtml(pump.state)}">
              <i></i>
              <b>${C.escapeHtml(pump.label)}</b>
              <em>${C.escapeHtml(pump.text)}</em>
            </div>
          `).join("")}
        </div>
      </article>
    `).join("");
  }

  function renderReturnCards(el, config, points) {
    if (!el) return;
    const returns = (config.return_points || []).length
      ? config.return_points
      : [
          { code: "gearbox_return_temp_c", name: "齿轮箱冷却回水" },
          { code: "vacuum_box_return_temp_c", name: "真空箱回水" },
          { code: "spray_box_return_temp_c", name: "喷淋箱回水" },
        ];
    el.innerHTML = returns.map((item) => {
      const point = points[item.code];
      const hasValue = point && point.value !== null && point.value !== undefined && point.value !== "";
      return `
        <article class="trend-detail ${hasValue ? "" : "trend-warning"}">
          <span>${C.escapeHtml(item.name)}</span>
          <strong>${C.escapeHtml(hasValue ? C.formatValue(point) : "待补录")}</strong>
          <small>${C.escapeHtml(hasValue ? "车间回水自然回池" : "当前没有自动采集，等待补录")}</small>
        </article>
      `;
    }).join("");
  }

  function renderChillerStatusList(el, points) {
    if (!el) return;
    const chilledDelta = pointNumber(points.chiller_chilled_inlet_temp_c) !== null && pointNumber(points.chiller_chilled_outlet_temp_c) !== null
      ? `${(pointNumber(points.chiller_chilled_inlet_temp_c) - pointNumber(points.chiller_chilled_outlet_temp_c)).toFixed(1)} °C`
      : "待采集";
    const coolingDelta = pointNumber(points.chiller_cooling_outlet_temp_c) !== null && pointNumber(points.chiller_cooling_inlet_temp_c) !== null
      ? `${(pointNumber(points.chiller_cooling_outlet_temp_c) - pointNumber(points.chiller_cooling_inlet_temp_c)).toFixed(1)} °C`
      : "待采集";
    const alarms = chillerAlarmRows(points);
    const activeAlarms = alarms.filter((row) => row.active);
    const rows = [
      {
        label: "温控偏差",
        value: pointNumber(points.chiller_sample_temp_c) !== null && pointNumber(points.chiller_set_temp_c) !== null
          ? `${(pointNumber(points.chiller_sample_temp_c) - pointNumber(points.chiller_set_temp_c)).toFixed(1)} °C`
          : "待采集",
        note: "当前温度 PV - 设定温度 SV",
        state: points.chiller_sample_temp_c && points.chiller_set_temp_c ? "" : "trend-warning",
      },
      {
        label: "冷冻水温差",
        value: chilledDelta,
        note: "冷冻进水 - 冷冻出水",
        state: chilledDelta === "待采集" ? "trend-warning" : "",
      },
      {
        label: "冷却水温差",
        value: coolingDelta,
        note: "冷却出水 - 冷却进水",
        state: coolingDelta === "待采集" ? "trend-warning" : "",
      },
      {
        label: "报警字",
        value: activeAlarms.length ? `${activeAlarms.length} 个非零` : "无报警",
        note: activeAlarms.length ? activeAlarms.map((row) => row.label).join("、") : "报警字均为 0",
        state: activeAlarms.length ? "trend-danger" : "",
      },
    ];
    el.innerHTML = rows.map((row) => `
      <article class="trend-detail ${row.state}">
        <span>${C.escapeHtml(row.label)}</span>
        <strong>${C.escapeHtml(row.value)}</strong>
        <small>${C.escapeHtml(row.note)}</small>
      </article>
    `).join("");
  }

  function deviceItem(name, type, point) {
    const missing = !point || point.value === null || point.value === undefined || point.value === "";
    const running = !missing && C.asOn(point.value);
    return {
      name,
      type,
      statusClass: missing ? "status-missing" : running ? "status-run" : "status-stop",
      statusText: missing ? "待接入" : running ? "运行" : "停止",
      value: point ? C.formatValue(point, "待接入") : "待接入",
      note: point ? (point.source || "自动采集") : "暂无点位",
    };
  }

  function renderDeviceCards(el, items) {
    if (!el) return;
    el.innerHTML = items.map((item) => `
      <article class="device-card">
        <div class="device-title">
          <strong>${C.escapeHtml(item.name)}</strong>
          <span class="status-dot ${C.escapeHtml(item.statusClass)}"></span>
        </div>
        <p class="muted">${C.escapeHtml(item.type)}</p>
        <h3>${C.escapeHtml(item.statusText)}</h3>
        <p>${C.escapeHtml(item.value)}</p>
        <small>${C.escapeHtml(item.note)}</small>
      </article>
    `).join("");
  }

  function markLiveSource(source) {
    const host = document.querySelector(".topbar-meta");
    if (!host) return;
    let badge = document.getElementById("liveSourceStatus");
    if (!badge) {
      badge = document.createElement("span");
      badge.id = "liveSourceStatus";
      badge.className = "pill";
      host.prepend(badge);
    }
    if (window.SmartOpsDemo?.enabled) {
      badge.textContent = "DEMO · 示例数据，非实时";
      badge.className = "pill pill-warn";
      return;
    }
    const age = Number.isFinite(Number(source?.age_seconds)) ? `${Number(source.age_seconds).toFixed(1)}s` : "年龄未知";
    const endpoint = source?.endpoint_name === "mac-secondary" ? "Mac 备" : source?.endpoint_name === "windows-primary" ? "Windows 主" : "不可用";
    const active = source?.live === true && source?.state === "active";
    badge.textContent = active ? `实时源：${endpoint} · ${age}` : "实时源：不可用 · 禁止展示旧值";
    badge.className = `pill ${active ? "pill-ok" : "pill-danger"}`;
    badge.title = source?.endpoint_url || source?.error || "没有活动 OPC UA 采集源";
  }

  function markOk(serverTime, health) {
    const status = document.getElementById("apiStatus");
    const refresh = document.getElementById("lastRefresh");
    if (status) {
      if (window.SmartOpsDemo?.enabled) {
        status.textContent = "演示模式";
        status.className = "pill pill-warn";
        if (refresh) refresh.textContent = "示例数据";
        return;
      }
      const relevantCodes = {
        dashboard: new Set(["pt100", "ubibot", "plc_chiller", "plc_pump_tower"]),
        "water-data": new Set(["pt100", "plc_pump_tower"]),
        "chiller-data": new Set(["plc_chiller"]),
        "barrel-weight": new Set(),
        trends: new Set(["pt100", "ubibot", "plc_chiller", "plc_pump_tower"]),
        recommendations: new Set(["pt100", "ubibot", "plc_pump_tower"]),
        "gas-data": new Set(),
      }[page];
      const staleGroups = health?.groups?.filter((group) => (
        group.status !== "ok" && (!relevantCodes || relevantCodes.has(group.code))
      )) || [];
      if (staleGroups.length) {
        status.textContent = staleGroups.length === 1 ? `${staleGroups[0].name}延迟` : "相关数据延迟";
        status.className = "pill pill-warn";
        status.title = staleGroups.map((group) => `${group.name}: ${group.message}`).join("；");
      } else {
        status.textContent = "API 正常";
        status.className = "pill pill-ok";
        status.title = "";
      }
    }
    if (refresh) refresh.textContent = `刷新 ${serverTime || new Date().toLocaleTimeString()}`;
    const errorPanel = document.querySelector(".api-error");
    if (errorPanel) errorPanel.remove();
  }

  function markError(error) {
    const status = document.getElementById("apiStatus");
    if (status) {
      status.textContent = "API 异常";
      status.className = "pill pill-danger";
    }
    console.error(error);
    const main = document.querySelector(".main");
    if (main && !document.querySelector(".api-error")) {
      const panel = document.createElement("section");
      panel.className = "panel api-error";
      panel.innerHTML = `<div class="empty">数据暂不可用：${C.escapeHtml(error.message)}</div>`;
      main.appendChild(panel);
    }
  }
})();

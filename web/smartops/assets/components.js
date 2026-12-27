(function () {
  const STATUS_POINTS = {
    chiller_1: "chiller_status",
    tower_1: "tower_1_status",
    tower_2: "tower_2_status",
    tower_3: "tower_3_status",
    chiller_condenser_tower_1: "chiller_condenser_tower_status",
    direct_pool_tower_2: "direct_tower_2_status",
    direct_pool_tower_3: "direct_tower_3_status",
    pool_pump: "pool_pump_status",
    workshop_supply_pump_1a: "workshop_supply_pump_1a_status",
    workshop_supply_pump_1b: "workshop_supply_pump_1b_status",
    workshop_supply_pump_2a: "workshop_supply_pump_2a_status",
    workshop_supply_pump_2b: "workshop_supply_pump_2b_status",
    workshop_supply_pump_3a: "workshop_supply_pump_3a_status",
    workshop_supply_pump_3b: "workshop_supply_pump_3b_status",
  };
  const MODE_LABELS = {
    direct_pool: "直连水池",
    chiller_condenser: "冷冻机散热",
    chiller: "冷冻机散热",
    stopped: "停止",
    stop: "停止",
  };

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (char) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    })[char]);
  }

  function formatValue(point, fallback = "缺数据") {
    if (!point || point.value === null || point.value === undefined || point.value === "") return fallback;
    if (point.raw?.kind === "fault_status") return asOn(point.value) ? "故障" : "正常";
    if (point.unit === "bool") return asOn(point.value) ? "运行" : "停止";
    const value = Number(point.value);
    const rawDecimals = Number(point.raw?.decimals);
    const decimals = Number.isInteger(rawDecimals) ? rawDecimals : Math.abs(value) >= 100 ? 1 : 2;
    const display = Number.isFinite(value)
      ? Number.isInteger(rawDecimals) ? value.toFixed(decimals) : value.toFixed(decimals).replace(/\.00$/, "")
      : point.value;
    return `${display}${point.unit && point.unit !== "bool" ? ` ${point.unit}` : ""}`;
  }

  function asOn(value) {
    const text = String(value).trim().toLowerCase();
    return ["1", "1.0", "true", "on", "running", "运行", "开", "开启"].includes(text);
  }

  function num(point) {
    if (!point || point.value === null || point.value === undefined || point.value === "") return null;
    const value = Number(point.value);
    return Number.isFinite(value) ? value : null;
  }

  function modeLabel(value) {
    const text = String(value ?? "").trim();
    return MODE_LABELS[text] || text || "待手动录入";
  }

  function sourceLabel(point) {
    if (!point) return "待采集";
    if (point.source === "manual_web") return "手动填写";
    if (point.source === "manual") return "手动录入";
    return point.source || "自动采集";
  }

  function getCoolingLimit(points, config) {
    const wetBulb = num(points.ambient_wet_bulb_c);
    const approach = Number(config.control?.tower_limit_approach_c ?? 3);
    return {
      wetBulb,
      approach,
      limit: wetBulb === null ? null : wetBulb + approach,
      switchLimit: Number(config.control?.chiller_switch_limit_c ?? 19),
    };
  }

  function poolState(points, recommendation) {
    const point = points.pool_temp_c;
    if (!point) {
      return {
        state: "warn",
        title: "缺少水池温度",
        message: recommendation?.message || "暂无法判断开塔或开冷机，需要接入 pool_temp_c。",
        value: null,
      };
    }
    const value = Number(point.value);
    if (!Number.isFinite(value)) {
      return { state: "warn", title: "水池温度异常", message: "水池温度不是有效数字。", value: null };
    }
    if (recommendation?.code === "reduce_cooling_towers_low_pool_temp") {
      return { state: "warn", title: "水池温度过低", message: recommendation.action, value };
    }
    return { state: "ok", title: "水池温度正常", message: recommendation?.action || "当前设备建议仅按湿球温度判断。", value };
  }

  function renderSystemBanner(el, state) {
    if (!el) return;
    el.className = `system-banner state-${state.state || "unknown"}`;
    el.querySelector("#bannerTitle").textContent = state.title;
    el.querySelector("#bannerMessage").textContent = state.message;
  }

  function renderPoolGauge(el, state) {
    if (!el) return;
    const value = state.value;
    const progress = Number.isFinite(value) ? Math.max(0, Math.min(100, ((value - 10) / 14) * 100)) : 24;
    const color = state.state === "ok" ? "var(--green)" : state.state === "danger" ? "var(--red)" : "var(--yellow)";
    el.innerHTML = `
      <div>
        <div class="gauge-ring" style="--gauge-progress:${progress}%;--gauge-color:${color}">
          <div>
            <div class="gauge-value">${Number.isFinite(value) ? value.toFixed(1) : "--"}</div>
            <div class="gauge-unit">°C</div>
          </div>
        </div>
        <div class="gauge-caption">目标区间 15-18°C</div>
      </div>
    `;
  }

  function renderMetrics(el, points, codes) {
    if (!el) return;
    el.innerHTML = codes.map(([code, label]) => {
      const point = points[code];
      return `
        <div class="metric-card">
          <span>${escapeHtml(label)}</span>
          <strong>${escapeHtml(formatValue(point))}</strong>
          <small>${escapeHtml(sourceLabel(point))}</small>
        </div>
      `;
    }).join("");
  }

  function renderLimitCards(el, points, config) {
    if (!el) return;
    const limit = getCoolingLimit(points, config);
    const wetThreshold = Number(config.control?.wet_bulb_chiller_threshold_c ?? 18);
    const poolThreshold = Number(config.control?.pool_reduce_tower_threshold_c ?? 12);
    const towerCount = Number(config.control?.tower_reduction_min_running_count ?? 2);
    const chillerState = limit.wetBulb === null ? "warn" : limit.wetBulb >= wetThreshold ? "danger" : "ok";
    el.innerHTML = [
      stateMetric("湿球温度", limit.wetBulb === null ? "待采集" : `${limit.wetBulb.toFixed(1)} °C`, "UbiBot 环境基准", limit.wetBulb === null ? "warn" : "ok"),
      stateMetric("冷冻机阈值", `${wetThreshold.toFixed(1)} °C`, limit.wetBulb !== null && limit.wetBulb >= wetThreshold ? "建议开启冷冻机" : "低于阈值建议冷却塔", chillerState),
      stateMetric("减塔水温", `${poolThreshold.toFixed(1)} °C`, `水温不高于此值时检查减塔`, "ok"),
      stateMetric("减塔台数", `≥${towerCount} 台`, "运行塔达到此数量才建议减少", "ok"),
    ].join("");
  }

  function renderTowerEvaluations(el, points, config) {
    if (!el) return;
    const towers = towerEvaluations(points, config);
    if (!towers.length) {
      el.innerHTML = `<div class="empty">暂无冷却塔配置</div>`;
      return;
    }
    el.innerHTML = towers.map((tower) => `
      <article class="tower-card grade-${escapeHtml(tower.grade)}">
        <div class="tower-card-top">
          <div>
            <span class="eyebrow">${escapeHtml(tower.name)}</span>
            <h3>${escapeHtml(tower.label)}</h3>
          </div>
          <span class="pill ${tower.pillClass}">${escapeHtml(tower.mode)}</span>
        </div>
        <div class="tower-reading">
          <strong>${escapeHtml(tower.outletText)}</strong>
          <span>出水温度</span>
        </div>
        <div class="tower-meta">
          <span>进水：${escapeHtml(tower.inletText)}</span>
          <span>进出水温差：${escapeHtml(tower.coolingDeltaText)}</span>
          <span>湿球差：${escapeHtml(tower.deltaText)}</span>
          <span>状态：${escapeHtml(tower.statusText)}</span>
          <span>来源：${escapeHtml(tower.sourceText)}</span>
        </div>
      </article>
    `).join("");
  }

  function renderModeSwitcher(el, points) {
    if (!el) return;
    const activeMode = modeLabel(points.tower_1_mode?.value);
    const modes = ["直连水池", "纯冷冻", "冷冻+冷塔", "停机观察"];
    el.innerHTML = `
      <p class="muted">当前塔1模式：${escapeHtml(activeMode)}。以下按钮为后续控制系统预留，当前不会下发指令。</p>
      <div class="mode-button-row">
        ${modes.map((mode) => `<button type="button" class="mode-button" disabled>${escapeHtml(mode)}<small>未接入控制</small></button>`).join("")}
      </div>
    `;
  }

  function renderAgentStatus(el, points) {
    if (!el) return;
    const completeness = dataCompleteness(points);
    el.textContent = `${window.SmartOpsDemo?.enabled ? "演示模式" : "AI智能体在线"} · 核心数据 ${completeness.ready}/${completeness.total}`;
    el.className = `pill ${completeness.ready === completeness.total ? "pill-ok" : "pill-warn"}`;
  }

  function renderAgentDecision(el, points, recommendation, config) {
    if (!el) return;
    const model = agentDecision(points, recommendation, config);
    el.className = `agent-decision state-${model.state}`;
    el.innerHTML = `
      <div class="agent-copy">
        <span class="eyebrow">AI Decision</span>
        <h2>${escapeHtml(model.title)}</h2>
        <div class="agent-action">
          <strong>${escapeHtml(model.action)}</strong>
          <span>${escapeHtml(model.summary)}</span>
        </div>
      </div>
      <div class="agent-result-badge">
        <span>当前状态</span>
        <strong>${escapeHtml(model.badge)}</strong>
        <small>${escapeHtml(model.completeness)}</small>
      </div>
    `;
  }

  function renderCoreSignals(el, points, config) {
    if (!el) return;
    const limit = getCoolingLimit(points, config);
    const pool = num(points.pool_temp_c);
    const towers = towerEvaluations(points, config);
    const towerInsight = compactTowerInsight(towers);
    const poolStateName = pool === null ? "warn" : pool < 15 || pool > 18 ? "warn" : "ok";
    const limitState = limit.limit === null ? "warn" : limit.limit > limit.switchLimit ? "danger" : "ok";
    const towerState = towerInsight.hasPoor ? "danger" : towerInsight.best ? "ok" : "warn";
    el.innerHTML = [
      signalCard("水池温度", pool === null ? "待补录" : `${pool.toFixed(1)}°C`, poolStateName, pool === null ? "缺少核心判断输入" : "目标 15-18°C"),
      signalCard("极限温度", limit.limit === null ? "待计算" : `${limit.limit.toFixed(1)}°C`, limitState, limit.limit !== null && limit.limit > limit.switchLimit ? "天气不支持直冷优先" : "湿球+3°C"),
      signalCard("塔效率", towerInsight.summary, towerState, towerInsight.note),
    ].join("");
  }

  function renderReturnSummary(el, points, config, historyPoints = []) {
    if (!el) return;
    const returns = returnTemperatures(points, config);
    const pool = poolInput(points, historyPoints);
    el.innerHTML = [
      `
      <article class="return-card return-pool pool-${escapeHtml(pool.state)} delta-${escapeHtml(pool.deltaState)}">
        <span>水池水温</span>
        <strong>${escapeHtml(pool.valueText)}</strong>
        <small>目标 15-18°C</small>
        <div class="input-delta">
          <b>${escapeHtml(pool.arrow)}</b>
          <em>${escapeHtml(pool.deltaText)}</em>
        </div>
      </article>
      `,
      ...returns.map((item) => `
      <article class="return-card return-input">
        <span>${escapeHtml(item.name)}</span>
        <strong>${escapeHtml(item.valueText)}</strong>
        <small>${escapeHtml(item.note)}</small>
      </article>
      `),
    ].join("");
  }

  function renderPoolChangeCard(el, points, historyPoints) {
    if (!el) return;
    const pool = num(points.pool_temp_c);
    const sorted = [...(historyPoints || [])].filter((point) => Number.isFinite(point.value)).sort((a, b) => a.time - b.time);
    const oldest = sorted[0];
    const latestHistory = sorted[sorted.length - 1];
    const latest = pool ?? latestHistory?.value ?? null;
    const delta = oldest && latest !== null ? latest - oldest.value : null;
    const state = latest === null ? "warn" : latest < 15 || latest > 18 ? "warn" : "ok";
    const deltaState = delta === null ? "warn" : delta > 0.05 ? "up" : delta < -0.05 ? "down" : "flat";
    const arrow = deltaState === "up" ? "↑" : deltaState === "down" ? "↓" : deltaState === "flat" ? "→" : "·";
    const deltaText = delta === null ? "历史不足" : `${delta >= 0 ? "+" : ""}${delta.toFixed(1)} °C`;
    const deltaNote = delta === null ? "需要至少两个水池样本" : deltaState === "up" ? "上一小时水池升温" : deltaState === "down" ? "上一小时水池降温" : "上一小时基本稳定";
    el.className = `pool-change-card pool-${state} delta-${deltaState}`;
    el.innerHTML = `
      <div>
        <span class="eyebrow">Pool Status</span>
        <h2>${latest === null ? "--" : latest.toFixed(1)}<small>°C</small></h2>
        <p>目标区间 15-18°C</p>
      </div>
      <div class="pool-delta">
        <strong>${escapeHtml(arrow)}</strong>
        <span>${escapeHtml(deltaText)}</span>
        <small>${escapeHtml(deltaNote)}</small>
      </div>
    `;
  }

  function renderTowerStandardCard(el, points, config) {
    if (!el) return;
    const limit = getCoolingLimit(points, config);
    const wetBulbBand = temperatureBand(limit.wetBulb, 10, 15);
    const idealBand = temperatureBand(limit.limit, 13, 18);
    el.innerHTML = `
      <div class="standard-title">
        <span class="eyebrow">Standard</span>
        <h3>湿球标准</h3>
      </div>
      <div class="standard-value standard-${escapeHtml(wetBulbBand)}">
        <span>湿球温度</span>
        <strong>${limit.wetBulb === null ? "--" : limit.wetBulb.toFixed(1)}<small>°C</small></strong>
        <em>${escapeHtml(temperatureBandLabel(wetBulbBand, "wet"))}</em>
      </div>
      <div class="standard-value standard-${escapeHtml(idealBand)}">
        <span>理想温度</span>
        <strong>${limit.limit === null ? "--" : limit.limit.toFixed(1)}<small>°C</small></strong>
        <em>${escapeHtml(temperatureBandLabel(idealBand, "ideal"))} · 湿球 + ${limit.approach.toFixed(1)}°C</em>
      </div>
      <p class="standard-rule">评价看“出水温度 - 湿球温度”：≤3 优秀，3-5 一般，≥5 不良。</p>
    `;
  }

  function temperatureBand(value, greenMax, yellowMax) {
    if (value === null || value === undefined || Number.isNaN(Number(value))) return "missing";
    const numeric = Number(value);
    if (numeric < greenMax) return "green";
    if (numeric <= yellowMax) return "yellow";
    return "red";
  }

  function temperatureBandLabel(band, type) {
    const labels = {
      wet: {
        green: "天气条件好",
        yellow: "天气一般",
        red: "天气偏高",
        missing: "待采集",
      },
      ideal: {
        green: "直冷条件好",
        yellow: "直冷一般",
        red: "直冷偏高",
        missing: "待计算",
      },
    };
    return labels[type]?.[band] || "待判断";
  }

  function renderTowerWorkTable(el, points, config) {
    if (!el) return;
    const towers = towerEvaluations(points, config);
    if (!towers.length) {
      el.innerHTML = `<div class="empty">暂无冷却塔配置</div>`;
      return;
    }
    el.innerHTML = `
      <div class="tower-work-table-wrap">
        <table class="tower-work-table">
          <thead>
            <tr>
              <th>冷却塔</th>
              <th>状态</th>
              <th>进水温度</th>
              <th>出水温度</th>
              <th>进出水温差</th>
              <th>极限温度</th>
              <th>评价</th>
            </tr>
          </thead>
          <tbody>
            ${towers.map((tower) => `
              <tr class="tower-row grade-${escapeHtml(tower.grade)}">
                <td><strong>${escapeHtml(tower.name)}</strong></td>
                <td>${escapeHtml(tower.statusText)}</td>
                <td>${escapeHtml(tower.inletText)}</td>
                <td>${escapeHtml(tower.outletText)}</td>
                <td>${escapeHtml(tower.coolingDeltaText)}</td>
                <td>${escapeHtml(tower.deltaText)}</td>
                <td><span class="grade-pill ${escapeHtml(tower.pillClass)}">${escapeHtml(tower.label)}</span></td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderProcessTopology(el, points, config) {
    if (!el) return;
    const pool = poolState(points);
    const limit = getCoolingLimit(points, config);
    const towers = towerEvaluations(points, config);
    const pumpGroups = workshopPumpGroups(config, points);
    const chillerPoint = points.chiller_status;
    const chillerRunning = chillerPoint ? asOn(chillerPoint.value) : false;
    const chillerState = !chillerPoint ? "missing" : chillerRunning ? "run" : "stop";
    const totalPumpPoint = points.pool_pump_status;
    const totalPumpRunning = totalPumpPoint ? asOn(totalPumpPoint.value) : false;
    const totalPumpText = totalPumpPoint ? formatValue(totalPumpPoint) : "总泵状态待接入";
    el.innerHTML = `
      <div class="process-map state-${escapeHtml(pool.state)}">
        <div class="process-stage stage-towers">
          ${towers.map((tower, index) => `
            <article class="map-node tower-node grade-${escapeHtml(tower.grade)} ${tower.running ? "node-run" : "node-stop"}" style="--node-index:${index}">
              <span class="node-kicker">${escapeHtml(tower.mode)}</span>
              <strong>${escapeHtml(tower.name)}</strong>
              <small>${escapeHtml(tower.statusText)} · 进水 ${escapeHtml(tower.inletText)} · 出水 ${escapeHtml(tower.outletText)} · ${escapeHtml(tower.coolingDeltaText)}</small>
              <i class="tower-fan"></i>
            </article>
          `).join("")}
        </div>

        <div class="process-stage stage-core">
          <article class="map-node chiller-node node-${escapeHtml(chillerState)}">
            <span class="node-kicker">兜底降温</span>
            <strong>冷冻机 1</strong>
            <small>${escapeHtml(chillerPoint ? formatValue(chillerPoint) : "待接入")}</small>
            <i class="chiller-core"></i>
          </article>
          <article class="pool-node pool-${escapeHtml(pool.state)}">
            <span>工艺水池</span>
            <strong>${escapeHtml(pool.value === null ? "待补录" : `${pool.value.toFixed(1)}°C`)}</strong>
            <small>目标 15-18°C · 极限 ${escapeHtml(limit.limit === null ? "待计算" : `${limit.limit.toFixed(1)}°C`)}</small>
            <div class="pool-water"></div>
          </article>
          <article class="map-node workshop-node">
            <span class="node-kicker">自然回水</span>
            <strong>车间用水</strong>
            <small>三组泵供水，回水自然回到水池</small>
          </article>
        </div>

        <div class="flow-line tower-flow"></div>
        <div class="flow-line chiller-flow ${chillerRunning ? "flow-active" : ""}"></div>
        <div class="flow-line supply-flow ${pumpGroups.some((group) => group.hasRunning) || totalPumpRunning ? "flow-active" : ""}"></div>
        <div class="flow-line return-flow"></div>

        <div class="process-stage stage-pumps">
          <div class="pump-room-head">
            <span class="eyebrow">Workshop Supply Pumps</span>
            <strong>水池下方三组供水泵</strong>
            <small>${escapeHtml(totalPumpText)} · 独立点位接入后自动替换状态</small>
          </div>
          <div class="pump-group-grid">
            ${pumpGroups.map((group) => `
              <article class="pump-group-card ${group.hasMissing ? "pump-pending" : group.hasRunning ? "pump-running" : "pump-stopped"}">
                <div>
                  <span>${escapeHtml(group.name)}</span>
                  <strong>一用一备</strong>
                  <small>${escapeHtml(group.summary)}</small>
                </div>
                <div class="pump-pair">
                  ${group.pumps.map((pump) => `
                    <div class="pump-chip pump-${escapeHtml(pump.state)}">
                      <i></i>
                      <b>${escapeHtml(pump.label)}</b>
                      <em>${escapeHtml(pump.text)}</em>
                    </div>
                  `).join("")}
                </div>
              </article>
            `).join("")}
          </div>
        </div>
      </div>
    `;
  }

  function renderReasoningTrace(el, points, recommendation, config) {
    if (!el) return;
    const limit = getCoolingLimit(points, config);
    const pool = num(points.pool_temp_c);
    const towers = towerEvaluations(points, config);
    const towerInsight = compactTowerInsight(towers);
    const action = actionPhrase(recommendation);
    const steps = [
      {
        label: "1. 水池状态",
        text: pool === null ? "缺少水池温度，不能判断是否达标。" : pool >= 15 && pool <= 18 ? `水池 ${pool.toFixed(1)}°C，处于目标区间。` : `水池 ${pool.toFixed(1)}°C，偏离 15-18°C。`,
        state: pool === null || pool < 15 || pool > 18 ? "warn" : "ok",
      },
      {
        label: "2. 天气能力",
        text: limit.limit === null ? "缺少湿球温度，无法计算极限温度。" : limit.limit > limit.switchLimit ? `极限温度 ${limit.limit.toFixed(1)}°C > ${limit.switchLimit.toFixed(1)}°C，建议准备冷机。` : `极限温度 ${limit.limit.toFixed(1)}°C，直冷仍有空间。`,
        state: limit.limit === null ? "warn" : limit.limit > limit.switchLimit ? "danger" : "ok",
      },
      {
        label: "3. 设备效率",
        text: towerInsight.detail,
        state: towerInsight.hasPoor ? "danger" : towerInsight.best ? "ok" : "warn",
      },
      {
        label: "4. 当前动作",
        text: action,
        state: recommendation?.severity === "action" ? "danger" : recommendation?.severity === "warning" ? "warn" : "ok",
      },
    ];
    el.innerHTML = steps.map((step) => `
      <div class="reason-step reason-${escapeHtml(step.state)}">
        <span>${escapeHtml(step.label)}</span>
        <strong>${escapeHtml(step.text)}</strong>
      </div>
    `).join("");
  }

  function renderCompactTowerInsight(el, points, config) {
    if (!el) return;
    const towers = towerEvaluations(points, config);
    const insight = compactTowerInsight(towers);
    el.innerHTML = `
      <div class="tower-insight-hero">
        <span class="eyebrow">综合判断</span>
        <strong>${escapeHtml(insight.summary)}</strong>
        <p>${escapeHtml(insight.detail)}</p>
      </div>
      <div class="tower-insight-list">
        ${towers.map((tower) => `
          <div class="tower-mini grade-${escapeHtml(tower.grade)}">
            <span>${escapeHtml(tower.name)}</span>
            <strong>${escapeHtml(tower.label)}</strong>
            <small>${escapeHtml(tower.deltaText)}</small>
          </div>
        `).join("")}
      </div>
    `;
  }

  function renderNextActions(el, points, recommendation, config) {
    if (!el) return;
    const missing = missingCoreData(points);
    const decision = recommendation?.decision || recommendation || {};
    const trends = recommendation?.trend_insights || recommendation?.data?.trend_insights || [];
    const actions = [];
    actions.push({
      title: "当前决策建议",
      text: actionPhrase(recommendation),
      state: decision.severity === "action" ? "danger" : decision.severity === "warning" ? "warn" : "ok",
      evidence: compactEvidence(recommendation),
    });
    if (missing.length) {
      actions.push({ title: "数据依据不足", text: `优先补录：${missing.join("、")}。`, state: "warn", evidence: "缺数据时不生成强动作。" });
    }
    trends.slice(0, 3).forEach((insight) => actions.push({
      title: `趋势研判 · ${insight.title || "观察"}`,
      text: insight.action || insight.message || "继续观察趋势变化。",
      state: insight.severity === "warning" ? "warn" : insight.severity === "danger" ? "danger" : "ok",
      evidence: insight.message || evidenceText(insight.evidence),
    }));
    el.innerHTML = actions.map((item) => `
      <article class="action-item action-${escapeHtml(item.state)}">
        <span>${escapeHtml(item.title)}</span>
        <strong>${escapeHtml(item.text)}</strong>
        ${item.evidence ? `<small class="action-evidence">依据：${escapeHtml(item.evidence)}</small>` : ""}
      </article>
    `).join("");
  }

  function renderRecommendation(el, recommendation) {
    if (!el) return;
    if (!recommendation) {
      el.innerHTML = `<div class="empty">暂无运行建议</div>`;
      return;
    }
    const decision = recommendation.decision || recommendation;
    const trends = recommendation.trend_insights || recommendation.data?.trend_insights || [];
    const pillClass = decision.severity === "action" ? "pill-danger" : decision.severity === "warning" ? "pill-warn" : "pill-ok";
    el.innerHTML = `
      <div class="recommendation-card">
        <span class="pill ${pillClass}">决策建议 · ${escapeHtml(decision.severity)}</span>
        <h2>${escapeHtml(decision.title)}</h2>
        <p>${escapeHtml(decision.message)}</p>
        <div class="recommendation-action"><strong>建议动作</strong><p>${escapeHtml(actionPhrase(recommendation))}</p></div>
        <p class="muted">依据：${escapeHtml(compactEvidence(recommendation))}</p>
        <div class="trend-detail-list">
          <h3>趋势研判</h3>
          ${trends.map((insight) => `
            <article class="trend-detail trend-${escapeHtml(insight.severity || "info")}">
              <span>${escapeHtml(insight.title || "趋势观察")}</span>
              <strong>${escapeHtml(insight.action || insight.message || "继续观察")}</strong>
              <small>${escapeHtml(insight.message || evidenceText(insight.evidence) || "暂无额外依据")}</small>
            </article>
          `).join("") || `<div class="empty">暂无趋势研判</div>`}
        </div>
      </div>
    `;
  }

  function renderStrategyChain(el, points, recommendation) {
    if (!el) return;
    const activeCode = recommendation?.code || "";
    const steps = [
      ["环境湿球", formatValue(points.ambient_wet_bulb_c), "missing_wet_bulb"],
      ["直连水池塔", towerSummary(points), "start_direct_tower"],
      ["工艺水池", formatValue(points.pool_temp_c), "pool_in_range"],
      ["冷冻机兜底", formatValue(points.chiller_status), "start_chiller"],
    ];
    el.innerHTML = steps.map(([title, value, code]) => `
      <div class="chain-step ${activeCode.includes(code) ? "active" : ""}">
        <span class="eyebrow">${escapeHtml(title)}</span>
        <h3>${escapeHtml(value)}</h3>
      </div>
    `).join("");
  }

  function towerSummary(points) {
    const tower1 = points.tower_1_status ? formatValue(points.tower_1_status) : "塔1缺数据";
    const tower2 = points.tower_2_status ? formatValue(points.tower_2_status) : "塔2缺数据";
    const tower3 = points.tower_3_status ? formatValue(points.tower_3_status) : "塔3缺数据";
    return `${tower1} / ${tower2} / ${tower3}`;
  }

  function stateMetric(label, value, note, state) {
    return `
      <div class="metric-card metric-${escapeHtml(state)}">
        <span>${escapeHtml(label)}</span>
        <strong>${escapeHtml(value)}</strong>
        <small>${escapeHtml(note)}</small>
      </div>
    `;
  }

  function towerEvaluations(points, config) {
    const limit = getCoolingLimit(points, config);
    const good = Number(config.control?.tower_outlet_good_approach_c ?? 3);
    const bad = Number(config.control?.tower_outlet_bad_approach_c ?? 5);
    const towers = config.towers || [];
    return towers.map((tower) => {
      const inletPoint = points[tower.inlet_temp_point];
      const outletPoint = points[tower.outlet_temp_point];
      const statusPoint = points[tower.status_point];
      const modePoint = points[tower.mode_point];
      const outlet = num(outletPoint);
      const inlet = num(inletPoint);
      const delta = outlet !== null && limit.wetBulb !== null ? outlet - limit.wetBulb : null;
      const coolingDelta = inlet !== null && outlet !== null ? inlet - outlet : null;
      const running = statusPoint ? asOn(statusPoint.value) : false;
      const stopped = Boolean(statusPoint) && !running;
      let grade = "missing";
      let label = "待采集";
      let pillClass = "pill-muted";
      if (stopped) {
        grade = "stopped";
        label = "停止";
        pillClass = "pill-muted";
      } else if (delta !== null && delta <= good) {
        grade = "excellent";
        label = "优秀";
        pillClass = "pill-ok";
      } else if (delta !== null && delta < bad) {
        grade = "normal";
        label = "一般";
        pillClass = "pill-warn";
      } else if (delta !== null) {
        grade = "poor";
        label = "不良";
        pillClass = "pill-danger";
      }
      return {
        name: tower.name || tower.id,
        mode: modeLabel(modePoint?.value),
        statusText: statusPoint ? formatValue(statusPoint) : "缺数据",
        sourceText: sourceLabel(outletPoint),
        inletText: inlet === null ? "待采集" : `${inlet.toFixed(1)} °C`,
        outletText: outlet === null ? "-- °C" : `${outlet.toFixed(1)} °C`,
        coolingDeltaText: stopped ? "停机不评价" : coolingDelta === null ? "待采集" : coolingDelta >= 0 ? `降温 ${coolingDelta.toFixed(1)} °C` : `升温 ${Math.abs(coolingDelta).toFixed(1)} °C`,
        limitText: limit.limit === null ? "待计算" : `${limit.limit.toFixed(1)} °C`,
        deltaText: stopped ? "停机不评价" : delta === null ? "待采集" : `${delta.toFixed(1)} °C`,
        grade,
        label,
        pillClass,
        running,
        advice: towerAdvice(grade, running),
      };
    });
  }

  function workshopPumpGroups(config, points) {
    const configured = Array.isArray(config.workshop_supply_pumps) ? config.workshop_supply_pumps : [];
    const groups = configured.length ? configured : [1, 2, 3].map((index) => ({
      id: `workshop_supply_pump_group_${index}`,
      name: `供水泵组${index}`,
      role: "车间供水",
      pumps: [
        { label: "A泵", status_point: `workshop_supply_pump_${index}a_status`, duty: "主用" },
        { label: "B泵", status_point: `workshop_supply_pump_${index}b_status`, duty: "备用" },
      ],
    }));
    return groups.map((group) => {
      const pumps = (group.pumps || []).map((pump) => {
        const point = points[pump.status_point];
        const missing = !point || point.value === null || point.value === undefined || point.value === "";
        const running = !missing && asOn(point.value);
        const state = missing ? "missing" : running ? "run" : "standby";
        return {
          label: pump.label || pump.asset_id || pump.status_point,
          duty: pump.duty || "主备",
          state,
          running,
          missing,
          text: missing ? `${pump.duty || "主备"}待接入` : running ? "运行" : `${pump.duty || "备用"}停止`,
        };
      });
      const hasRunning = pumps.some((pump) => pump.running);
      const hasMissing = pumps.some((pump) => pump.missing);
      const runningLabels = pumps.filter((pump) => pump.running).map((pump) => pump.label);
      return {
        id: group.id,
        name: group.name || group.id,
        role: group.role || "车间供水",
        pumps,
        hasRunning,
        hasMissing,
        summary: hasMissing ? "独立状态待接入" : hasRunning ? `${runningLabels.join("、")}运行` : "两台均停止",
      };
    });
  }

  function towerAdvice(grade, running) {
    if (grade === "missing") return "补录出水";
    if (grade === "stopped") return "停机不评价";
    if (grade === "excellent") return running ? "保持运行" : "优先备用";
    if (grade === "normal") return running ? "继续观察" : "备用观察";
    if (grade === "poor") return running ? "安排巡检" : "暂不优先";
    return "继续观察";
  }

  function returnPointDefs(config) {
    const configured = Array.isArray(config.return_points) ? config.return_points.filter((item) => item.code) : [];
    if (configured.length) return configured;
    return [
      { code: "gearbox_return_temp_c", name: "齿轮箱冷却回水" },
      { code: "vacuum_box_return_temp_c", name: "真空箱回水" },
      { code: "spray_box_return_temp_c", name: "喷淋箱回水" },
    ];
  }

  function returnTemperatures(points, config) {
    return returnPointDefs(config).map((item) => {
      const point = points[item.code];
      const value = num(point);
      return {
        code: item.code,
        name: item.name || item.code,
        value,
        valueText: value === null ? "待补录" : `${value.toFixed(1)} °C`,
        state: "input",
        note: value === null ? "待手动录入" : "车间回水输入",
      };
    });
  }

  function poolInput(points, historyPoints) {
    const pool = num(points.pool_temp_c);
    const sorted = [...(historyPoints || [])].filter((point) => Number.isFinite(point.value)).sort((a, b) => a.time - b.time);
    const oldest = sorted[0];
    const latestHistory = sorted[sorted.length - 1];
    const latest = pool ?? latestHistory?.value ?? null;
    const delta = oldest && latest !== null ? latest - oldest.value : null;
    const deltaState = delta === null ? "warn" : delta > 0.05 ? "up" : delta < -0.05 ? "down" : "flat";
    return {
      state: latest === null ? "warn" : latest < 15 || latest > 18 ? "warn" : "ok",
      valueText: latest === null ? "待补录" : `${latest.toFixed(1)} °C`,
      deltaState,
      arrow: deltaState === "up" ? "↑" : deltaState === "down" ? "↓" : deltaState === "flat" ? "→" : "·",
      deltaText: delta === null ? "历史不足" : `${delta >= 0 ? "+" : ""}${delta.toFixed(1)} °C / 1h`,
    };
  }

  function dataCompleteness(points) {
    const required = [
      "pool_temp_c",
      "ambient_wet_bulb_c",
      "gearbox_return_temp_c",
      "vacuum_box_return_temp_c",
      "spray_box_return_temp_c",
      "tower_1_outlet_temp_c",
      "tower_2_outlet_temp_c",
      "tower_3_outlet_temp_c",
    ];
    const ready = required.filter((code) => points[code] && points[code].value !== null && points[code].value !== undefined && points[code].value !== "").length;
    return { ready, total: required.length };
  }

  function missingCoreData(points) {
    const labels = {
      pool_temp_c: "水池温度",
      ambient_wet_bulb_c: "湿球温度",
      gearbox_return_temp_c: "齿轮箱回水",
      vacuum_box_return_temp_c: "真空箱回水",
      spray_box_return_temp_c: "喷淋箱回水",
      tower_1_outlet_temp_c: "塔1出水",
      tower_2_outlet_temp_c: "塔2出水",
      tower_3_outlet_temp_c: "塔3出水",
    };
    return Object.entries(labels)
      .filter(([code]) => !points[code] || points[code].value === null || points[code].value === undefined || points[code].value === "")
      .map(([, label]) => label);
  }

  function agentDecision(points, recommendation, config) {
    const completeness = dataCompleteness(points);
    const missing = missingCoreData(points);
    const action = actionPhrase(recommendation);
    const limit = getCoolingLimit(points, config);
    let state = recommendation?.severity === "action" ? "danger" : recommendation?.severity === "warning" ? "warn" : "ok";
    let title = decisionTitle(recommendation);
    let summary = recommendation?.message || "AI 正在等待现场数据。";
    const reason = recommendation?.reason || "基于水池温度、湿球极限和三塔效率综合判断。";

    if (missing.length) {
      state = state === "danger" ? "danger" : "warn";
      summary = `${summary} 仍缺少 ${missing.join("、")}，AI 会降低判断置信。`;
    }

    return {
      state,
      title,
      summary,
      action,
      reason,
      badge: state === "danger" ? "需处理" : state === "warn" ? "需关注" : "安全",
      completeness: `核心数据 ${completeness.ready}/${completeness.total}`,
    };
  }

  function decisionTitle(recommendation) {
    const code = recommendation?.code || "";
    if (code === "pool_in_range") return "水池温度正常";
    if (code === "pool_too_cold") return "水池偏冷，减少冷却";
    if (code.includes("start_chiller") || code.includes("use_chiller")) return "准备启用冷冻机";
    if (code === "start_direct_tower") return "优先开启冷却塔";
    if (code.includes("missing")) return "等待关键数据";
    if (recommendation?.title) return recommendation.title;
    return "AI 正在形成判断";
  }

  function actionPhrase(recommendation) {
    const decision = recommendation?.decision || recommendation || {};
    const code = decision.code || "";
    if (code === "reduce_cooling_towers_low_pool_temp") return "水池温度不高于 12°C 且多台冷却塔运行，建议减少冷却塔数量";
    if (code === "start_chiller_wet_bulb_18_or_above") return "湿球温度达到或超过 18°C，建议开启冷冻机";
    if (code === "start_cooling_tower_wet_bulb_below_18") return "湿球温度低于 18°C，建议开启冷却塔";
    if (code.includes("missing_wet")) return "恢复湿球温度采集";
    return decision.action || recommendation?.action || "继续观察，等待下一轮数据";
  }

  function consolidationAction(consolidation) {
    if (!consolidation?.keep_tower || !consolidation?.stop_towers?.length) return "";
    const keep = consolidation.keep_tower.name || consolidation.keep_tower.tower_id;
    const stop = consolidation.stop_towers.map((tower) => tower.name || tower.tower_id).join("、");
    return `保留 ${keep} 运行，如需节能可试停验证 ${stop}，观察水池是否仍稳定`;
  }

  function compactEvidence(recommendation) {
    const evidence = recommendation?.evidence || recommendation?.data?.evidence || {};
    const pool = evidence.pool || {};
    const siteWeather = evidence.site_weather || {};
    const parts = [];
    if (Number.isFinite(Number(pool.value_c))) {
      parts.push(`水池 ${Number(pool.value_c).toFixed(1)}°C`);
    }
    if (Number.isFinite(Number(siteWeather.cooling_limit_temp_c))) {
      parts.push(`现场湿球+3 ${Number(siteWeather.cooling_limit_temp_c).toFixed(1)}°C`);
    }
    const running = evidence.running_direct_towers || [];
    if (running.length) {
      parts.push(`运行塔 ${running.length} 台`);
    }
    return parts.length ? parts.join("，") : recommendation?.reason || "依据不足，等待更多现场数据";
  }

  function evidenceText(evidence) {
    if (!evidence || typeof evidence !== "object") return "";
    if (Number.isFinite(Number(evidence.forecast_3h_cooling_limit_c))) {
      return `3小时预测湿球+3 ${Number(evidence.forecast_3h_cooling_limit_c).toFixed(1)}°C`;
    }
    if (Number.isFinite(Number(evidence.delta_c))) {
      return `变化 ${Number(evidence.delta_c).toFixed(1)}°C`;
    }
    if (Array.isArray(evidence.return_trends)) {
      return evidence.return_trends.map((item) => `${item.name}+${Number(item.delta_c).toFixed(1)}°C`).join("，");
    }
    if (Array.isArray(evidence.towers)) {
      return evidence.towers.map((tower) => `${tower.name || tower.tower_id} 差值 ${Number(tower.approach_c).toFixed(1)}°C`).join("，");
    }
    return "";
  }

  function effectiveTowerAction(consolidation) {
    if (!consolidation?.keep_tower) return "";
    const keep = consolidation.keep_tower.name || consolidation.keep_tower.tower_id;
    return `保持 ${keep} 运行，先观察水池温度是否回落，不要急着再开塔`;
  }

  function signalCard(label, value, state, note) {
    return `
      <article class="signal-card signal-${escapeHtml(state)}">
        <span>${escapeHtml(label)}</span>
        <strong>${escapeHtml(value)}</strong>
        <small>${escapeHtml(note)}</small>
      </article>
    `;
  }

  function compactTowerInsight(towers) {
    const known = towers.filter((tower) => tower.running && !["missing", "stopped"].includes(tower.grade));
    if (!known.length) {
      const stoppedCount = towers.filter((tower) => tower.grade === "stopped").length;
      return {
        best: null,
        hasPoor: false,
        summary: stoppedCount ? "运行塔待评价" : "待补录塔数据",
        note: stoppedCount ? "停机塔不参与评价" : "缺少塔出水温度",
        detail: stoppedCount ? "当前停机冷却塔不参与效率评价，只对正在运行的冷却塔判断效果。" : "缺少三塔出水温度，暂时无法评价冷却塔效率。",
      };
    }
    const score = { excellent: 3, normal: 2, poor: 1, missing: 0, stopped: 0 };
    const best = [...known].sort((a, b) => score[b.grade] - score[a.grade])[0];
    const poor = known.filter((tower) => tower.grade === "poor");
    const normal = known.filter((tower) => tower.grade === "normal");
    const summary = poor.length ? `${best.name}最佳，${poor.map((tower) => tower.name).join("、")}不良` : `${best.name}效果最佳`;
    const note = poor.length ? "存在低效塔" : normal.length ? "部分塔一般" : "三塔效率良好";
    const detailParts = [
      `${best.name} 当前${best.label}`,
      poor.length ? `${poor.map((tower) => tower.name).join("、")}效率不良` : "",
      normal.length ? `${normal.map((tower) => tower.name).join("、")}表现一般` : "",
    ].filter(Boolean);
    return {
      best,
      hasPoor: poor.length > 0,
      summary,
      note,
      detail: detailParts.join("；") + "。",
    };
  }

  function renderDevices(el, config, points, compact = false) {
    if (!el) return;
    const assetOrder = [
      "process_pool",
      "tower_1",
      "tower_2",
      "tower_3",
      "chiller_1",
      "pool_pump",
      "workshop_supply_pump_1a",
      "workshop_supply_pump_1b",
      "workshop_supply_pump_2a",
      "workshop_supply_pump_2b",
      "workshop_supply_pump_3a",
      "workshop_supply_pump_3b",
      "ubibot_ambient",
    ];
    el.innerHTML = assetOrder.map((assetId) => {
      const asset = config.assets?.[assetId] || { name: assetId, type: "unknown" };
      const pointCode = STATUS_POINTS[assetId];
      const point = pointCode ? points[pointCode] : assetId === "process_pool" ? points.pool_temp_c : points.ambient_wet_bulb_c;
      const missing = !point;
      const running = pointCode && point ? asOn(point.value) : Boolean(point);
      const statusClass = missing ? "status-missing" : running ? "status-run" : "status-stop";
      const statusText = missing ? "缺数据" : pointCode ? (running ? "运行" : "停止") : "有数据";
      return `
        <article class="device-card">
          <div class="device-title">
            <strong>${escapeHtml(asset.name)}</strong>
            <span class="status-dot ${statusClass}"></span>
          </div>
          <p class="muted">${escapeHtml(asset.type)}</p>
          <h3>${escapeHtml(statusText)}</h3>
          <p>${escapeHtml(formatValue(point, "等待接入"))}</p>
          <small>${escapeHtml(sourceLabel(point))}</small>
        </article>
      `;
    }).join("");
    el.classList.toggle("compact", compact);
  }

  function renderPointTable(el, points) {
    if (!el) return;
    const rows = Object.values(points || {});
    if (!rows.length) {
      el.innerHTML = `<div class="empty">暂无标准点位</div>`;
      return;
    }
    el.innerHTML = `
      <div class="table-wrap">
        <table>
          <thead><tr><th>点位</th><th>名称</th><th>值</th><th>来源</th><th>质量</th><th>更新时间</th></tr></thead>
          <tbody>
            ${rows.map((point) => `
              <tr>
                <td>${escapeHtml(point.point_code)}</td>
                <td>${escapeHtml(point.display_name)}</td>
                <td>${escapeHtml(formatValue(point))}</td>
                <td>${escapeHtml(sourceLabel(point))}</td>
                <td>${escapeHtml(point.quality)}</td>
                <td>${escapeHtml(point.ingested_at || point.source_ts || "-")}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
      </div>
    `;
  }

  function renderJson(el, data) {
    if (!el) return;
    el.innerHTML = `<pre class="code-block">${escapeHtml(JSON.stringify(data, null, 2))}</pre>`;
  }

  window.SmartOpsComponents = {
    asOn,
    escapeHtml,
    formatValue,
    poolState,
    renderAgentStatus,
    renderAgentDecision,
    renderCoreSignals,
    renderReturnSummary,
    renderPoolChangeCard,
    renderTowerStandardCard,
    renderTowerWorkTable,
    renderProcessTopology,
    renderReasoningTrace,
    renderCompactTowerInsight,
    renderNextActions,
    renderSystemBanner,
    renderPoolGauge,
    renderMetrics,
    renderLimitCards,
    renderTowerEvaluations,
    renderModeSwitcher,
    renderRecommendation,
    renderStrategyChain,
    renderDevices,
    workshopPumpGroups,
    towerEvaluations,
    getCoolingLimit,
    renderPointTable,
    renderJson,
  };
})();

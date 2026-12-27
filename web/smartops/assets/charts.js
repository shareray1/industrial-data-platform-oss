(function () {
  const COLORS = ["#22d3ee", "#34d399", "#fbbf24", "#fb7185", "#a78bfa", "#60a5fa"];

  function renderLineChart(el, series, options = {}) {
    if (!el) return;
    const cleanSeries = series
      .map((item, index) => ({
        ...item,
        color: item.color || COLORS[index % COLORS.length],
        points: (item.points || []).filter((point) => Number.isFinite(point.value)),
      }))
      .filter((item) => item.points.length > 0);

    if (!cleanSeries.length) {
      el.innerHTML = `<div class="empty">暂无历史曲线数据</div>`;
      return;
    }

    const width = 820;
    const height = options.height || 300;
    const unit = options.unit || "";
    const pad = { top: 26, right: 22, bottom: 38, left: 54 };
    const allPoints = cleanSeries.flatMap((item) => item.points);
    const minTime = Math.min(...allPoints.map((point) => point.time));
    const maxTime = Math.max(...allPoints.map((point) => point.time));
    const minValue = Math.min(...allPoints.map((point) => point.value));
    const maxValue = Math.max(...allPoints.map((point) => point.value));
    const valuePadding = Math.max((maxValue - minValue) * 0.12, 1);
    const yMin = minValue - valuePadding;
    const yMax = maxValue + valuePadding;

    const x = (time) => {
      if (maxTime === minTime) return pad.left;
      return pad.left + ((time - minTime) / (maxTime - minTime)) * (width - pad.left - pad.right);
    };
    const y = (value) => pad.top + (1 - (value - yMin) / (yMax - yMin)) * (height - pad.top - pad.bottom);

    const renderedSeries = cleanSeries.map((item) => ({
      ...item,
      points: item.points.map((point) => ({ ...point, x: x(point.time), y: y(point.value) })),
    }));

    const lines = renderedSeries.map((item) => {
      const d = item.points.map((point, index) => `${index === 0 ? "M" : "L"} ${point.x.toFixed(1)} ${point.y.toFixed(1)}`).join(" ");
      return `<path class="chart-line" d="${d}" stroke="${item.color}"></path>`;
    }).join("");

    const legend = cleanSeries.map((item, index) => {
      const xPos = pad.left + index * 150;
      return `<g transform="translate(${xPos}, 16)"><circle r="4" fill="${item.color}"></circle><text class="chart-label" x="10" y="4">${escapeHtml(item.name)}</text></g>`;
    }).join("");

    const yLabels = [yMin, (yMin + yMax) / 2, yMax].map((value) => {
      const yy = y(value);
      return `<g><line class="chart-axis" x1="${pad.left}" x2="${width - pad.right}" y1="${yy}" y2="${yy}"></line><text class="chart-label" x="8" y="${yy + 4}">${value.toFixed(1)}</text></g>`;
    }).join("");

    const lastPoint = renderedSeries[0].points[renderedSeries[0].points.length - 1];
    el.innerHTML = `
      <div class="interactive-chart" data-chart-width="${width}">
        <svg class="svg-chart interactive-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="趋势曲线">
          ${yLabels}
          <line class="chart-axis" x1="${pad.left}" x2="${width - pad.right}" y1="${height - pad.bottom}" y2="${height - pad.bottom}"></line>
          ${lines}
          ${legend}
          <line class="chart-focus-line" x1="${lastPoint.x.toFixed(1)}" x2="${lastPoint.x.toFixed(1)}" y1="${pad.top}" y2="${height - pad.bottom}"></line>
          <circle class="chart-focus-dot" r="6" cx="${lastPoint.x.toFixed(1)}" cy="${lastPoint.y.toFixed(1)}"></circle>
          <rect class="chart-hitbox" x="${pad.left}" y="${pad.top}" width="${width - pad.left - pad.right}" height="${height - pad.top - pad.bottom}"></rect>
        </svg>
        <div class="chart-tooltip">${tooltipMarkup({ ...lastPoint, name: renderedSeries[0].name }, unit)}</div>
      </div>
    `;

    attachMultiSeriesInteraction(el, renderedSeries, width, height, unit);
  }

  function renderInteractiveLineChart(el, series, options = {}) {
    if (!el) return;
    const item = {
      ...series,
      color: series.color || COLORS[0],
      points: (series.points || []).filter((point) => Number.isFinite(point.time) && Number.isFinite(point.value)).sort((a, b) => a.time - b.time),
    };

    if (item.points.length === 0) {
      el.innerHTML = `<div class="empty">暂无水池温度曲线数据</div>`;
      return;
    }

    const width = 920;
    const height = options.height || 340;
    const unit = options.unit || "";
    const pad = { top: 44, right: 28, bottom: 42, left: 56 };
    const minTime = Math.min(...item.points.map((point) => point.time));
    const maxTime = Math.max(...item.points.map((point) => point.time));
    const minValue = Math.min(...item.points.map((point) => point.value));
    const maxValue = Math.max(...item.points.map((point) => point.value));
    const valuePadding = Math.max((maxValue - minValue) * 0.18, 0.8);
    const yMin = minValue - valuePadding;
    const yMax = maxValue + valuePadding;
    const x = (time) => maxTime === minTime ? pad.left : pad.left + ((time - minTime) / (maxTime - minTime)) * (width - pad.left - pad.right);
    const y = (value) => pad.top + (1 - (value - yMin) / (yMax - yMin)) * (height - pad.top - pad.bottom);
    const renderedPoints = item.points.map((point) => ({ ...point, x: x(point.time), y: y(point.value) }));
    const path = renderedPoints.map((point, index) => `${index === 0 ? "M" : "L"} ${point.x.toFixed(1)} ${point.y.toFixed(1)}`).join(" ");
    const maxPoint = renderedPoints.reduce((best, point) => point.value > best.value ? point : best, renderedPoints[0]);
    const minPoint = renderedPoints.reduce((best, point) => point.value < best.value ? point : best, renderedPoints[0]);
    const yLabels = [yMin, (yMin + yMax) / 2, yMax].map((value) => {
      const yy = y(value);
      return `<g><line class="chart-axis" x1="${pad.left}" x2="${width - pad.right}" y1="${yy}" y2="${yy}"></line><text class="chart-label" x="8" y="${yy + 4}">${value.toFixed(1)}</text></g>`;
    }).join("");
    const extrema = [
      marker(maxPoint, `最高 ${maxPoint.value.toFixed(1)}${unit}`, "max"),
      marker(minPoint, `最低 ${minPoint.value.toFixed(1)}${unit}`, "min"),
    ].join("");

    el.innerHTML = `
      <div class="interactive-chart" data-chart-width="${width}">
        <svg class="svg-chart interactive-svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="${escapeHtml(item.name)}近24小时曲线">
          ${yLabels}
          <line class="chart-axis" x1="${pad.left}" x2="${width - pad.right}" y1="${height - pad.bottom}" y2="${height - pad.bottom}"></line>
          <path class="chart-area" d="${path} L ${renderedPoints[renderedPoints.length - 1].x.toFixed(1)} ${height - pad.bottom} L ${renderedPoints[0].x.toFixed(1)} ${height - pad.bottom} Z"></path>
          <path class="chart-line" d="${path}" stroke="${item.color}"></path>
          ${extrema}
          <line class="chart-focus-line" x1="${renderedPoints[renderedPoints.length - 1].x}" x2="${renderedPoints[renderedPoints.length - 1].x}" y1="${pad.top}" y2="${height - pad.bottom}"></line>
          <circle class="chart-focus-dot" r="6" cx="${renderedPoints[renderedPoints.length - 1].x}" cy="${renderedPoints[renderedPoints.length - 1].y}"></circle>
          <rect class="chart-hitbox" x="${pad.left}" y="${pad.top}" width="${width - pad.left - pad.right}" height="${height - pad.top - pad.bottom}"></rect>
        </svg>
        <div class="chart-tooltip">${tooltipMarkup(renderedPoints[renderedPoints.length - 1], unit)}</div>
      </div>
    `;

    attachInteraction(el, renderedPoints, width, unit);
  }

  function renderDualAxisPairChart(el, pairs, options = {}) {
    if (!el) return;
    const cleanPairs = (pairs || []).map((pair) => ({
      ...pair,
      loadColor: pair.loadColor || COLORS[0],
      frequencyColor: pair.frequencyColor || COLORS[3],
      points: (pair.points || [])
        .filter((point) => Number.isFinite(point.time) && Number.isFinite(point.loadValue) && Number.isFinite(point.frequencyValue))
        .sort((a, b) => a.time - b.time),
    })).filter((pair) => pair.points.length > 0);

    if (!cleanPairs.length) {
      el.innerHTML = `<div class="empty">暂无水泵频率与产线开机数量数据</div>`;
      return;
    }

    const width = 920;
    const height = options.panelHeight || 260;
    const pad = { top: 42, right: 72, bottom: 42, left: 58 };
    const charts = cleanPairs.map((pair) => dualAxisPairSvg(pair, width, height, pad)).join("");
    el.innerHTML = `<div class="dual-axis-pair-chart">${charts}</div>`;
  }

  function dualAxisPairSvg(pair, width, height, pad) {
    const points = pair.points;
    const minTime = Math.min(...points.map((point) => point.time));
    const maxTime = Math.max(...points.map((point) => point.time));
    const loadValues = points.map((point) => point.loadValue);
    const frequencyValues = points.map((point) => point.frequencyValue);
    const loadMax = Math.max(...loadValues, 1);
    const frequencyMin = Math.min(...frequencyValues);
    const frequencyMax = Math.max(...frequencyValues);
    const frequencyPadding = Math.max((frequencyMax - frequencyMin) * 0.18, 1);
    const yLoadMax = Math.ceil(loadMax + 1);
    const yFrequencyMin = Math.max(0, frequencyMin - frequencyPadding);
    const yFrequencyMax = frequencyMax + frequencyPadding;
    const x = (time) => maxTime === minTime ? pad.left : pad.left + ((time - minTime) / (maxTime - minTime)) * (width - pad.left - pad.right);
    const yLoad = (value) => pad.top + (1 - value / yLoadMax) * (height - pad.top - pad.bottom);
    const yFrequency = (value) => pad.top + (1 - (value - yFrequencyMin) / (yFrequencyMax - yFrequencyMin)) * (height - pad.top - pad.bottom);
    const rendered = points.map((point) => ({
      ...point,
      x: x(point.time),
      yLoad: yLoad(point.loadValue),
      yFrequency: yFrequency(point.frequencyValue),
    }));
    const loadPath = rendered.map((point, index) => `${index === 0 ? "M" : "L"} ${point.x.toFixed(1)} ${point.yLoad.toFixed(1)}`).join(" ");
    const frequencyPath = rendered.map((point, index) => `${index === 0 ? "M" : "L"} ${point.x.toFixed(1)} ${point.yFrequency.toFixed(1)}`).join(" ");
    const loadTicks = [0, yLoadMax / 2, yLoadMax].map((value) => {
      const yy = yLoad(value);
      return `<g><line class="chart-axis" x1="${pad.left}" x2="${width - pad.right}" y1="${yy.toFixed(1)}" y2="${yy.toFixed(1)}"></line><text class="chart-label" x="10" y="${(yy + 4).toFixed(1)}">${value.toFixed(0)}</text></g>`;
    }).join("");
    const frequencyTicks = [yFrequencyMin, (yFrequencyMin + yFrequencyMax) / 2, yFrequencyMax].map((value) => {
      const yy = yFrequency(value);
      return `<text class="chart-label chart-label-right" x="${width - 8}" y="${(yy + 4).toFixed(1)}">${value.toFixed(1)}</text>`;
    }).join("");
    const dateLabels = rendered.map((point) => {
      const date = new Date(point.time);
      const label = `${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
      return `<text class="chart-label" x="${point.x.toFixed(1)}" y="${height - 12}" text-anchor="middle">${label}</text>`;
    }).join("");
    const loadDots = rendered.map((point) => `<circle cx="${point.x.toFixed(1)}" cy="${point.yLoad.toFixed(1)}" r="4.8" fill="${pair.loadColor}"></circle>`).join("");
    const frequencyDots = rendered.map((point) => `<circle cx="${point.x.toFixed(1)}" cy="${point.yFrequency.toFixed(1)}" r="4.8" fill="${pair.frequencyColor}"></circle>`).join("");
    const partialBands = rendered
      .filter((point) => Number.isFinite(point.coverageHours) && point.coverageHours < 20)
      .map((point) => `<rect x="${(point.x - 5).toFixed(1)}" y="${pad.top}" width="10" height="${height - pad.top - pad.bottom}" fill="#fbbf24" fill-opacity="0.18"></rect>`)
      .join("");
    const valueLabels = rendered.map((point) => `
      <g class="pair-point-label">
        <text x="${point.x.toFixed(1)}" y="${(point.yLoad - 10).toFixed(1)}" text-anchor="middle" fill="${pair.loadColor}">${point.loadValue.toFixed(0)}</text>
        <text x="${point.x.toFixed(1)}" y="${(point.yFrequency + 18).toFixed(1)}" text-anchor="middle" fill="${pair.frequencyColor}">${point.frequencyValue.toFixed(1)}</text>
      </g>
    `).join("");

    return `
      <div class="pair-chart-section">
        <div class="pair-chart-title">
          <strong>${escapeHtml(pair.title || "")}</strong>
          <span><i style="background:${pair.loadColor}"></i>${escapeHtml(pair.loadLabel || "开机数")} <i style="background:${pair.frequencyColor}"></i>${escapeHtml(pair.frequencyLabel || "频率")}</span>
        </div>
        <svg class="svg-chart pair-svg-chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="${escapeHtml(pair.title || "产线负荷与泵频率")}">
          ${partialBands}
          ${loadTicks}
          ${frequencyTicks}
          <line class="chart-axis" x1="${pad.left}" x2="${width - pad.right}" y1="${height - pad.bottom}" y2="${height - pad.bottom}"></line>
          <path class="chart-line" d="${loadPath}" stroke="${pair.loadColor}"></path>
          <path class="chart-line" d="${frequencyPath}" stroke="${pair.frequencyColor}"></path>
          ${loadDots}
          ${frequencyDots}
          ${valueLabels}
          ${dateLabels}
        </svg>
      </div>
    `;
  }

  function readingsToPoints(readings) {
    return (readings || [])
      .filter((item) => item?.quality !== "bad" && item?.value !== null && item?.value !== undefined && item?.value !== "")
      .map((item) => ({
        time: Date.parse(item.ingested_at || item.source_ts || ""),
        value: Number(item.value),
      }))
      .filter((point) => Number.isFinite(point.time) && Number.isFinite(point.value));
  }

  function marker(point, label, kind) {
    const textX = point.x > 720 ? point.x - 10 : point.x + 10;
    const anchor = point.x > 720 ? "end" : "start";
    const textY = kind === "max" ? point.y - 12 : point.y + 24;
    return `
      <g class="chart-extreme chart-${kind}">
        <circle cx="${point.x.toFixed(1)}" cy="${point.y.toFixed(1)}" r="5"></circle>
        <text x="${textX.toFixed(1)}" y="${textY.toFixed(1)}" text-anchor="${anchor}">${escapeHtml(label)}</text>
      </g>
    `;
  }

  function attachInteraction(el, points, width, unit) {
    const svg = el.querySelector(".interactive-svg");
    const hitbox = el.querySelector(".chart-hitbox");
    const focusLine = el.querySelector(".chart-focus-line");
    const focusDot = el.querySelector(".chart-focus-dot");
    const tooltip = el.querySelector(".chart-tooltip");
    if (!svg || !hitbox || !focusLine || !focusDot || !tooltip) return;

    const update = (clientX) => {
      const rect = svg.getBoundingClientRect();
      const localX = ((clientX - rect.left) / rect.width) * width;
      const nearest = points.reduce((best, point) => Math.abs(point.x - localX) < Math.abs(best.x - localX) ? point : best, points[0]);
      focusLine.setAttribute("x1", nearest.x);
      focusLine.setAttribute("x2", nearest.x);
      focusDot.setAttribute("cx", nearest.x);
      focusDot.setAttribute("cy", nearest.y);
      tooltip.innerHTML = tooltipMarkup(nearest, unit);
      const left = Math.max(12, Math.min(rect.width - 190, (nearest.x / width) * rect.width - 90));
      const top = Math.max(12, (nearest.y / Number(svg.viewBox.baseVal.height || 340)) * rect.height - 48);
      tooltip.style.left = `${left}px`;
      tooltip.style.top = `${top}px`;
      tooltip.classList.add("visible");
    };

    hitbox.addEventListener("pointermove", (event) => update(event.clientX));
    hitbox.addEventListener("pointerdown", (event) => {
      hitbox.setPointerCapture(event.pointerId);
      update(event.clientX);
    });
    hitbox.addEventListener("pointerleave", () => tooltip.classList.remove("visible"));
  }

  function attachMultiSeriesInteraction(el, series, width, height, unit) {
    const svg = el.querySelector(".interactive-svg");
    const hitbox = el.querySelector(".chart-hitbox");
    const focusLine = el.querySelector(".chart-focus-line");
    const focusDot = el.querySelector(".chart-focus-dot");
    const tooltip = el.querySelector(".chart-tooltip");
    if (!svg || !hitbox || !focusLine || !focusDot || !tooltip) return;

    const allPoints = series.flatMap((item) => item.points.map((point) => ({ ...point, name: item.name })));
    const svgHeight = Number(svg.viewBox.baseVal.height || height || 300);
    const update = (clientX, clientY) => {
      const rect = svg.getBoundingClientRect();
      const localX = ((clientX - rect.left) / rect.width) * width;
      const localY = ((clientY - rect.top) / rect.height) * svgHeight;
      const nearest = allPoints.reduce((best, point) => {
        const bestDx = best.x - localX;
        const bestDy = best.y - localY;
        const pointDx = point.x - localX;
        const pointDy = point.y - localY;
        return (pointDx * pointDx + pointDy * pointDy) < (bestDx * bestDx + bestDy * bestDy) ? point : best;
      }, allPoints[0]);
      focusLine.setAttribute("x1", nearest.x);
      focusLine.setAttribute("x2", nearest.x);
      focusDot.setAttribute("cx", nearest.x);
      focusDot.setAttribute("cy", nearest.y);
      tooltip.innerHTML = tooltipMarkup(nearest, unit);
      const left = Math.max(12, Math.min(rect.width - 180, (nearest.x / width) * rect.width - 88));
      const top = Math.max(12, (nearest.y / svgHeight) * rect.height - 62);
      tooltip.style.left = `${left}px`;
      tooltip.style.top = `${top}px`;
      tooltip.classList.add("visible");
    };

    hitbox.addEventListener("pointermove", (event) => update(event.clientX, event.clientY));
    hitbox.addEventListener("pointerdown", (event) => {
      hitbox.setPointerCapture(event.pointerId);
      update(event.clientX, event.clientY);
    });
    hitbox.addEventListener("pointerleave", () => tooltip.classList.remove("visible"));
  }

  function tooltipMarkup(point, unit) {
    const label = point.name ? `${escapeHtml(point.name)} ` : "";
    return `
      <strong class="chart-tooltip-value">${label}${point.value.toFixed(1)}${escapeHtml(unit)}</strong>
      <span class="chart-tooltip-time">${escapeHtml(formatTime(point.time))}</span>
    `;
  }

  function formatTime(time) {
    const date = new Date(time);
    if (Number.isNaN(date.getTime())) return "--";
    return `${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")} ${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
  }

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (char) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    })[char]);
  }

  window.SmartOpsCharts = { renderLineChart, renderInteractiveLineChart, renderDualAxisPairChart, readingsToPoints };
})();

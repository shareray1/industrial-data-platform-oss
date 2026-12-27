(function () {
  'use strict';
  var root = document.getElementById('esp32PoolMonitor');
  if (!root) return;
  var timer;
  var fields = [
    ['esp32_pool_water_level_cm', '水池水位', 'cm'],
    ['esp32_pool_temperature_c', 'ESP32 水温', '°C'],
    ['esp32_pool_usage_window_m3', '前一天用水量', 'm³'],
    ['esp32_pool_alarm_code', '水位报警', '']
  ];
  var status = root.querySelector('[data-pool-status]');
  var target = root.querySelector('[data-pool-values]');
  var source = root.querySelector('[data-pool-source]');
  var cards = fields.map(function (field) {
    var card = document.createElement('div');
    card.className = 'metric-card';
    var label = document.createElement('div'); label.className = 'muted'; label.textContent = field[1];
    var value = document.createElement('strong'); value.style.cssText = 'display:block;font-size:30px;margin:12px 0';
    var note = document.createElement('small'); note.className='muted';
    card.appendChild(label); card.appendChild(value); card.appendChild(note); target.appendChild(card);
    return { field: field, value: value, note: note };
  });
  function unavailable(message) {
    status.textContent = message; status.className = 'pill pill-warn';
    cards.forEach(function(c){c.value.textContent='—';c.note.textContent='等待有效采集';});
  }
  async function refresh() {
    var controller = new AbortController();
    var timeout = setTimeout(function(){controller.abort();}, 3000);
    try {
      var res = await fetch('/api/latest', {cache:'no-store',signal:controller.signal});
      if (!res.ok) throw new Error('api');
      var data = await res.json(); var points = data.points || {};
      var online = points.esp32_pool_online;
      var onlineAge=online && online.source_ts ? (Date.now()-Date.parse(online.source_ts))/1000 : Infinity;
      var live = online && online.source==='idp_opcua' && online.quality==='good' && online.value===1 && onlineAge>=-5 && onlineAge<=30;
      status.textContent=live ? 'ESP32 在线' : 'ESP32 离线 / 数据过期';
      status.className=live ? 'pill pill-good' : 'pill pill-warn';
      cards.forEach(function(c){
        var p=points[c.field[0]];
        var age=p && p.source_ts ? (Date.now()-Date.parse(p.source_ts))/1000 : Infinity;
        var usable=live && p && p.source==='idp_opcua' && p.quality==='good' && age>=-5 && age<=30 && p.value!==null && Number.isFinite(Number(p.value));
        if(c.field[0]==='esp32_pool_usage_window_m3') {
          var start=points.esp32_pool_usage_window_start_epoch;
          var end=points.esp32_pool_usage_window_end_epoch;
          var validWindow=start && end && start.quality==='good' && end.quality==='good' && Number(end.value)>Number(start.value);
          c.value.textContent=usable && validWindow ? Number(p.value).toFixed(1)+' m³' : '—';
          function windowTime(point){return new Date(Number(point.value)*1000).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false});}
          c.note.textContent=validWindow ? windowTime(start)+' ～ '+windowTime(end) : '等待有效用水窗口';
          var over=points.esp32_pool_usage_over;
          if(usable && validWindow && over && over.quality==='good' && over.value===1)c.note.textContent+=' · 用水量超限';
          return;
        }
        c.value.textContent=usable ? (c.field[0]==='esp32_pool_alarm_code' ? ({0:'正常',1:'高水位报警',2:'低水位报警'}[p.value] || '未知代码') : Number(p.value).toFixed(1)+' '+c.field[2]) : '—';
        c.note.textContent=p && p.source_ts ? '采样：'+new Date(p.source_ts).toLocaleString('zh-CN')+(usable?'':' · 无效或过期') : '等待有效采集';
      });
      source.textContent='独立水池监测 · 离线时显示数据过期，恢复后自动更新。';
    } catch(e) { unavailable('水池数据暂不可用'); }
    finally { clearTimeout(timeout); timer=setTimeout(refresh,5000); }
  }
  unavailable('等待 ESP32 数据'); refresh();
  window.addEventListener('pagehide',function(){clearTimeout(timer);});
})();

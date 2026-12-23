/* ============================================================
   高考数据平台 · 前端逻辑
   页面共六个：地图 / 院校 / 洞察 / AI / 方案 / 状态
   所有数据都走本地 Spring Boot 接口，前端只负责拼装与渲染
   ============================================================ */
(function () {
  'use strict';

  var C = {
    brand: '#4d8dff',
    brand2: '#22d3ee',
    teal: '#2dd4bf',
    amber: '#f5a524',
    rose: '#ff6b6b',
    violet: '#a78bfa',
    ink: '#e8efff',
    ink2: '#a9b7cf',
    muted: '#7e8ca6',
    line: 'rgba(255,255,255,.085)'
  };

  var state = {
    tab: 'map',
    provinceId: 24,
    year: 2025,
    subjectId: 1,
    page: 1,
    size: 20,
    subjects: [],
    years: [],
    maps: {},     // echarts 实例
    picked: {},   // 院校对比勾选，id -> 列表行数据
  };

  var $ = function (id) { return document.getElementById(id); };
  var esc = function (s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  };
  var fmt = function (n) {
    if (n == null || n === '') return '—';
    var v = Number(n);
    if (!isFinite(v)) return '—';
    return v.toLocaleString('zh-CN');
  };
  var one = function (n) { return n == null || n === '' ? '—' : Number(n).toFixed(1); };

  function api(url, opts) {
    return fetch(url, opts).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    }).then(function (body) {
      if (body.code !== undefined && body.code !== 0 && body.code !== 200) {
        throw new Error(body.message || '接口返回异常');
      }
      return body;
    });
  }

  /* ---------------- 选项卡 ---------------- */
  var TITLES = {
    map: ['院校地图', '全国双一流院校按所在地打点，点击看该校在当地的门槛'],
    schools: ['院校浏览', '按所在地、类型、性质、标签筛选，点院校名看详情'],
    insight: ['数据洞察', '该省当年的录取分布与专业热度'],
    ai: ['AI 顾问', '把位次和想法写清楚，结合库里的候选给建议'],
    plans: ['我的方案', '登录、档案、生成与提交志愿方案'],
    sys: ['系统状态', '数据规模、缓存命中与索引设计']
  };

  var SUBJECT_NAMES = {};

  // 院校地图 / 院校浏览 / 详情 / 对比固定看库里最新一年，不跟随其他页面的年份切换
  function schoolYear() {
    return state.years && state.years.length ? Number(state.years[0]) : Number(state.year);
  }
  function scopeYear() {
    return (state.tab === 'map' || state.tab === 'schools') ? schoolYear() : Number(state.year);
  }

  function currentScope() {
    var prov = (state.provinces || []).find(function (p) { return Number(p.id) === Number(state.provinceId); });
    var sub = SUBJECT_NAMES[state.subjectId] || '';
    return [prov ? prov.name : '', scopeYear() + ' 年', sub].filter(Boolean).join(' · ');
  }

  function switchTab(tab) {
    state.tab = tab;
    var items = document.querySelectorAll('.nav-item');
    for (var i = 0; i < items.length; i++) {
      items[i].classList.toggle('is-on', items[i].getAttribute('data-tab') === tab);
    }
    var pages = document.querySelectorAll('.page');
    for (var j = 0; j < pages.length; j++) {
      pages[j].classList.toggle('is-on', pages[j].id === 'page-' + tab);
    }
    $('pageTitle').textContent = TITLES[tab][0];
    $('pageSub').textContent = TITLES[tab][1] + '　★ ' + currentScope();

    if (tab === 'map') loadMap();
    if (tab === 'schools') loadSchools(1);
    if (tab === 'insight') loadInsight();
    if (tab === 'sys') loadSys();
    if (tab === 'plans') loadPlansTab();
    // 图表在隐藏容器里初始化会拿到 0 宽度，切过来要重算
    setTimeout(function () {
      Object.keys(state.maps).forEach(function (k) { state.maps[k].resize(); });
    }, 60);
  }

  /* ---------------- 下拉选项 ---------------- */
  function fillSelect(el, list, value, label) {
    if (!el) return;
    el.innerHTML = list.map(function (it) {
      var v = typeof it === 'object' ? it[value] : it;
      var t = typeof it === 'object' ? it[label] : it;
      return '<option value="' + v + '">' + esc(t) + '</option>';
    }).join('');
  }

  function loadMeta() {
    return api('/api/schools/options').then(function (body) {
      var d = body.data || {};
      state.provinces = d.provinces || [];
      var provHtml = state.provinces.map(function (p) {
        return '<option value="' + p.id + '">' + esc(p.name) + '</option>';
      }).join('');

      ['mapProvince', 'insProvince', 'aiProvince'].forEach(function (id) {
        var el = $(id);
        if (el) el.innerHTML = provHtml;
      });
      var sc = $('scProvince');
      if (sc) sc.innerHTML = '<option value="">不限</option>' + provHtml;

      var typeHtml = '<option value="">不限</option>' + (d.types || []).map(function (t) {
        return '<option value="' + esc(t.name) + '">' + esc(t.name) + '</option>';
      }).join('');
      if ($('scType')) $('scType').innerHTML = typeHtml;

      syncSelects();
      return loadYears(state.provinceId);
    });
  }

  function syncSelects() {
    ['mapProvince', 'insProvince', 'aiProvince'].forEach(function (id) {
      if ($(id)) $(id).value = state.provinceId;
    });
  }

  function loadYears(provinceId) {
    return api('/api/options?provinceId=' + provinceId).then(function (body) {
      var d = body.data || {};
      state.years = (d.years || []).slice().reverse();
      state.subjects = d.subjects || [];
      SUBJECT_NAMES = {};
      state.subjects.forEach(function (s) { SUBJECT_NAMES[s.id] = s.subject_name; });

      var yearHtml = state.years.map(function (y) {
        return '<option value="' + y + '">' + y + ' 年</option>';
      }).join('') || '<option value="">无数据</option>';
      ['insYear'].forEach(function (id) {
        if ($(id)) $(id).innerHTML = yearHtml;
        if ($(id)) $(id).value = state.year;
      });
      if (state.years.length && state.years.indexOf(Number(state.year)) < 0) {
        state.year = state.years[0];
        ['insYear'].forEach(function (id) { if ($(id)) $(id).value = state.year; });
      }
      if ($('scYear')) $('scYear').value = schoolYear() + ' 年（固定最新）';

      var subHtml = state.subjects.map(function (s) {
        return '<option value="' + s.id + '">' + esc(s.subject_name) + '</option>';
      }).join('') || '<option value="">—</option>';
      ['insSubject', 'aiSubject', 'mapSubject'].forEach(function (id) {
        if ($(id)) $(id).innerHTML = subHtml;
        if ($(id)) $(id).value = state.subjectId;
      });
      if (state.subjects.length) {
        var ids = state.subjects.map(function (s) { return Number(s.id); });
        if (ids.indexOf(Number(state.subjectId)) < 0) {
          state.subjectId = ids[0];
          ['insSubject', 'aiSubject', 'mapSubject'].forEach(function (id) {
            if ($(id)) $(id).value = state.subjectId;
          });
        }
      }
      $('sideMeta').textContent = state.years.length + ' 个年度 · ' + state.subjects.length + ' 个科类';
      $('pageSub').textContent = TITLES[state.tab][1] + '　★ ' + currentScope();
      return true;
    });
  }

  /* ---------------- 顶部徽章 ---------------- */
  function loadBadges() {
    api('/api/schools/badges?provinceId=' + state.provinceId
      + '&year=' + scopeYear() + '&subjectId=' + state.subjectId)
      .then(function (body) {
        var d = body.data || {};
        $('bgSchools').textContent = fmt(d.schools);
        $('bgMajors').textContent = fmt(d.majors);
        $('bgRecords').textContent = fmt(d.records);
        $('bgDyl').textContent = fmt(d.dylSchools);
      }).catch(function () {
        ['bgSchools', 'bgMajors', 'bgRecords', 'bgDyl'].forEach(function (id) {
          $(id).textContent = '—';
        });
      });
  }

  /* ---------------- 通用标签 ---------------- */
  function tagHtml(it) {
    var out = '';
    if (Number(it.is985) === 1) out += '<span class="tag tag-985">985</span>';
    else if (Number(it.is211) === 1) out += '<span class="tag tag-211">211</span>';
    if (Number(it.isDyl) === 1 && Number(it.is985) !== 1 && Number(it.is211) !== 1) {
      out += '<span class="tag tag-dyl">双一流</span>';
    }
    return out;
  }

  function renderKpis(id, arr) {
    $(id).innerHTML = arr.map(function (k) {
      return '<div class="kpi ' + (k.cls || '') + '">'
        + '<div class="k-label">' + esc(k.label) + '</div>'
        + '<div class="k-value">' + esc(k.value) + '</div>'
        + '<div class="k-sub">' + esc(k.sub || '') + '</div>'
        + '</div>';
    }).join('');
  }

  /* ---------------- 院校地图（只展示双一流院校） ---------------- */
  function loadMap() {
    api('/api/schools/map?provinceId=' + state.provinceId + '&year=' + schoolYear()
      + '&subjectId=' + state.subjectId)
      .then(function (body) {
        var pts = (body.data || []).filter(function (p) { return Number(p.isDyl) === 1; });
        drawMap(pts);
        $('mapHint').textContent = '共 ' + pts.length + ' 所双一流院校在 ' + schoolYear() + ' 年有招生记录，'
          + '取自院校维度表的经纬度；点的颜色按 985 / 211 / 其他双一流区分，非双一流院校不上图。';
        renderRankList(pts);
      }).catch(function (e) {
        $('mapHint').textContent = '地图数据加载失败：' + e.message;
      });
  }

  function drawMap(pts) {
    var el = $('mapBox');
    if (!state.maps.map) state.maps.map = echarts.init(el, null, { renderer: 'canvas' });
    var chart = state.maps.map;

    var groups = [
      { name: '985', color: C.amber, data: [] },
      { name: '211', color: C.brand, data: [] },
      { name: '双一流', color: C.teal, data: [] }
    ];
    pts.forEach(function (p) {
      var i = Number(p.is985) === 1 ? 0 : Number(p.is211) === 1 ? 1 : Number(p.isDyl) === 1 ? 2 : -1;
      if (i < 0) return;
      groups[i].data.push({
        name: p.name,
        value: [Number(p.lng), Number(p.lat), Number(p.minScore || 0)],
        id: p.id,
        rank: p.minRank,
        province: p.province
      });
    });

    chart.setOption({
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'item',
        backgroundColor: 'rgba(8,13,23,.94)',
        borderColor: 'rgba(255,255,255,.12)',
        textStyle: { color: C.ink, fontSize: 12 },
        formatter: function (o) {
          if (!o.data || !o.data.value) return '';
          var d = o.data;
          return '<b>' + d.name + '</b><br/>' + (d.province || '') + ' · 最低分 '
            + (d.value[2] ? d.value[2].toFixed(0) : '—')
            + (d.rank ? '<br/>最低位次 ' + Number(d.rank).toLocaleString('zh-CN') : '');
        }
      },
      geo: {
        map: 'china',
        roam: true,
        zoom: 1.68,
        center: [104, 34.6],
        itemStyle: {
          areaColor: 'rgba(16,26,44,.92)',
          borderColor: 'rgba(99,140,200,.32)',
          borderWidth: .8
        },
        emphasis: {
          itemStyle: { areaColor: 'rgba(35,58,96,.95)' },
          label: { show: false }
        }
      },
      series: groups.map(function (g) {
        return {
          name: g.name,
          type: 'scatter',
          coordinateSystem: 'geo',
          symbolSize: 5.6,
          itemStyle: { color: g.color, opacity: .95 },
          emphasis: { scale: 1.8 },
          data: g.data
        };
      })
    }, true);
  }

  function renderRankList(pts) {
    var list = pts.filter(function (p) { return p.minRank; })
      .sort(function (a, b) { return Number(a.minRank) - Number(b.minRank); })
      .slice(0, 30);
    $('mapSideTitle').textContent = '双一流门槛最高的 30 所';
    $('mapRankList').innerHTML = list.map(function (p) {
      return '<div class="rank-row" data-school="' + p.id + '">'
        + '<span class="r-name">' + esc(p.name) + '</span>'
        + '<span class="r-val">' + fmt(p.minRank) + '</span>'
        + '</div>';
    }).join('') || '<p class="hint">该口径下没有记录。</p>';
  }

  /* ---------------- 院校浏览 ---------------- */
  function loadSchools(page) {
    state.page = page || 1;
    var q = new URLSearchParams();
    q.set('page', state.page);
    q.set('size', state.size);
    q.set('provinceId', state.provinceId);
    q.set('year', schoolYear());
    q.set('subjectId', state.subjectId);
    q.set('sort', $('scSort').value);
    if ($('scKeyword').value.trim()) q.set('keyword', $('scKeyword').value.trim());
    if ($('scProvince').value) q.set('schoolProvinceId', $('scProvince').value);
    if ($('scType').value) q.set('schoolType', $('scType').value);
    if ($('scLevel').value) q.set('level', $('scLevel').value);
    if ($('scNature').value) q.set('nature', $('scNature').value);
    var tag = $('scTag').value;
    if (tag === '985') q.set('is985', 1);
    if (tag === '211') q.set('is211', 1);
    if (tag === 'dyl') q.set('isDyl', 1);

    $('scBody').innerHTML = '<tr><td class="empty" colspan="10">查询中…</td></tr>';

    api('/api/schools?' + q.toString()).then(function (body) {
      var d = body.data || {};
      var list = d.list || [];
      state.rows = list;
      $('scCount').textContent = '共 ' + fmt(d.total) + ' 所 · ' + body.costMs + ' ms';

      if (!list.length) {
        $('scBody').innerHTML = '<tr><td class="empty" colspan="10">没有符合条件的院校，换个关键词试试。</td></tr>';
        $('scPager').innerHTML = '';
        return;
      }

      $('scBody').innerHTML = list.map(function (s) {
        var loc = [s.schoolProvince, s.city].filter(function (x, i, a) {
          return x && a.indexOf(x) === i;
        }).join(' · ');
        return '<tr>'
          + '<td><input type="checkbox" class="pick" data-pick="' + s.id + '"'
          + (state.picked[s.id] ? ' checked' : '') + '></td>'
          + '<td><span class="strong link" data-school="' + s.id + '">' + esc(s.name) + '</span> '
          + tagHtml(s) + '</td>'
          + '<td>' + esc(loc || '—') + '</td>'
          + '<td>' + esc(s.level || '—') + '</td>'
          + '<td>' + esc(s.schoolType || '—') + '</td>'
          + '<td>' + esc(s.nature || '未标注') + '</td>'
          + '<td class="num" style="text-align:right">' + (s.majorCnt == null ? '—' : s.majorCnt) + '</td>'
          + '<td class="num" style="text-align:right">' + (s.minScore == null ? '<span class="abs">未招生</span>' : fmt(s.minScore)) + '</td>'
          + '<td class="num" style="text-align:right">' + (s.minRank == null ? '<span class="abs">未招生</span>' : fmt(s.minRank)) + '</td>'
          + '<td style="text-align:right"><span class="link" data-school="' + s.id + '">查看</span></td>'
          + '</tr>';
      }).join('');

      renderPager(d.total, d.page, d.size);
    }).catch(function (e) {
      $('scBody').innerHTML = '<tr><td class="empty" colspan="10">加载失败：' + esc(e.message) + '</td></tr>';
    });
  }

  function renderPager(total, page, size) {
    var pages = Math.max(1, Math.ceil(total / size));
    var out = [];
    out.push('<button data-page="' + (page - 1) + '"' + (page <= 1 ? ' disabled' : '') + '>上一页</button>');

    var start = Math.max(1, page - 2);
    var end = Math.min(pages, start + 4);
    start = Math.max(1, end - 4);
    for (var i = start; i <= end; i++) {
      out.push('<button data-page="' + i + '"' + (i === page ? ' class="on"' : '') + '>' + i + '</button>');
    }
    out.push('<button data-page="' + (page + 1) + '"' + (page >= pages ? ' disabled' : '') + '>下一页</button>');
    out.push('<span class="p-info">第 ' + page + ' / ' + pages + ' 页 · 共 ' + fmt(total) + ' 所</span>');
    $('scPager').innerHTML = out.join('');
  }

  /* ---------------- 院校详情弹窗 ---------------- */
  function openSchool(id) {
    if (!id) return;
    $('modal').classList.add('is-on');
    $('mdName').textContent = '加载中…';
    $('mdSub').textContent = '';
    $('mdTags').innerHTML = '';
    $('mdMajors').innerHTML = '';
    $('mdMajorMeta').textContent = '';

    var y = schoolYear();
    api('/api/schools/' + id + '?provinceId=' + state.provinceId
      + '&year=' + y + '&subjectId=' + state.subjectId)
      .then(function (body) {
        var d = body.data || {};
        var s = d.school || {};
        $('mdName').textContent = s.name || '—';
        var loc = [s.schoolProvince, s.city].filter(function (x, i, a) {
          return x && a.indexOf(x) === i;
        }).join(' · ');
        $('mdSub').textContent = [loc, s.level, s.schoolType, s.nature]
          .filter(Boolean).join(' · ') || '—';
        $('mdTags').innerHTML = tagHtml(s);

        var majors = d.majors || [];
        $('mdMajorMeta').textContent = majors.length
          ? y + ' 年（固定最新）· ' + majors.length + ' 个专业'
          : '该省 ' + y + ' 年没有分专业记录';
        $('mdMajors').innerHTML = majors.length ? majors.map(function (m) {
          return '<tr><td>' + esc(m.name) + '</td>'
            + '<td>' + esc(m.batch || '—') + '</td>'
            + '<td class="num" style="text-align:right">' + fmt(m.minScore) + '</td>'
            + '<td class="num" style="text-align:right">' + fmt(m.minRank) + '</td>'
            + '<td class="num" style="text-align:right">' + (m.admitCount ? fmt(m.admitCount) : '<span class="abs">未公布</span>') + '</td></tr>';
        }).join('') : '<tr><td class="empty" colspan="5">没有记录</td></tr>';

        drawTrend(d.trend || []);
      }).catch(function (e) {
        $('mdName').textContent = '加载失败';
        $('mdSub').textContent = e.message;
      });
  }

  function drawTrend(trend) {
    if (!state.maps.trend) state.maps.trend = echarts.init($('mdTrend'), null, { renderer: 'canvas' });
    var chart = state.maps.trend;
    var rows = trend.slice().sort(function (a, b) { return a.year - b.year; });

    chart.setOption({
      backgroundColor: 'transparent',
      grid: { left: 46, right: 16, top: 22, bottom: 26 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'rgba(8,13,23,.94)',
        borderColor: 'rgba(255,255,255,.12)',
        textStyle: { color: C.ink, fontSize: 12 },
        formatter: function (p) {
          var d = p[0];
          var row = rows[d.dataIndex] || {};
          return d.axisValue + ' 年<br/>最低位次 ' + Number(d.value).toLocaleString('zh-CN')
            + (row.batch ? '<br/><span style="color:#8794ab">' + row.batch + '</span>' : '');
        }
      },
      xAxis: {
        type: 'category',
        data: rows.map(function (r) { return r.year; }),
        axisLine: { lineStyle: { color: C.line } },
        axisLabel: { color: C.muted, fontSize: 11 },
        axisTick: { show: false }
      },
      yAxis: {
        type: 'value',
        inverse: true,
        scale: true,
        splitLine: { lineStyle: { color: 'rgba(255,255,255,.05)' } },
        axisLabel: { color: C.muted, fontSize: 11, formatter: kfmt }
      },
      series: [{
        type: 'line',
        smooth: true,
        symbolSize: 7,
        data: rows.map(function (r) { return r.minRank; }),
        lineStyle: { color: C.brand, width: 2.4, shadowColor: 'rgba(77,141,255,.5)', shadowBlur: 12 },
        itemStyle: { color: C.brand, borderColor: '#0b111d', borderWidth: 2 },
        areaStyle: {
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: 'rgba(77,141,255,.28)' },
            { offset: 1, color: 'rgba(77,141,255,0)' }
          ])
        }
      }]
    }, true);
  }

  // 详情弹窗和对比弹窗都要关，否则遮罩留在页面上，后面的点击全被吃掉
  function closeModal() {
    $('modal').classList.remove('is-on');
    $('cmpModal').classList.remove('is-on');
  }

  /* ---------------- 院校对比 ---------------- */
  function updateCompareBtn() {
    var n = Object.keys(state.picked).length;
    var btn = $('btnCompare');
    btn.disabled = n < 2;
    btn.textContent = n ? '对比 ' + n + ' 所' : '对比院校';
  }

  function openCompare() {
    var rows = Object.keys(state.picked).map(function (k) { return state.picked[k]; });
    if (rows.length < 2) return;

    $('cmpModal').classList.add('is-on');
    $('cmpSub').textContent = rows.length + ' 所院校 · ' + currentScope() + ' 的口径';

    var fields = [
      ['所在地', function (r) { return [r.schoolProvince, r.city].filter(function (x, i, a) { return x && a.indexOf(x) === i; }).join(' '); }],
      ['层次', function (r) { return r.level; }],
      ['类型', function (r) { return r.schoolType; }],
      ['性质', function (r) { return r.nature; }],
      ['标签', function (r) { return tagText(r) || '—'; }],
      ['招生专业', function (r) { return r.majorCnt ? r.majorCnt + ' 个' : '—'; }],
      ['最低分', function (r) { return fmt(r.minScore); }],
      ['最低位次', function (r) { return fmt(r.minRank); }]
    ];

    var head = '<thead><tr><th style="width:110px">对比项</th>'
      + rows.map(function (r) {
        return '<th>' + esc(r.name) + ' ' + tagHtml(r) + '</th>';
      }).join('') + '</tr></thead>';

    var body = '<tbody>' + fields.map(function (f) {
      return '<tr><td class="cmp-key">' + f[0] + '</td>'
        + rows.map(function (r) {
          var v = f[1](r);
          return '<td>' + (v === undefined || v === null || v === '' ? '—' : esc(String(v))) + '</td>';
        }).join('') + '</tr>';
    }).join('') + '</tbody>';

    $('cmpTable').innerHTML = head + body;

    // 历年位次叠在一起看，谁的线更靠上谁更难考
    var palette = [C.brand, C.teal, C.amber, C.violet];
    Promise.all(rows.map(function (r) {
      return api('/api/schools/' + r.id + '?provinceId=' + state.provinceId
        + '&year=' + schoolYear() + '&subjectId=' + state.subjectId).catch(function () { return null; });
    })).then(function (res) {
      var years = {};
      var series = [];
      res.forEach(function (body, i) {
        if (!body) return;
        var trend = (body.data || {}).trend || [];
        if (!trend.length) return;
        var map = {};
        trend.forEach(function (t) { map[t.year] = t.minRank; years[t.year] = 1; });
        series.push({
          name: rows[i].name,
          type: 'line',
          smooth: true,
          symbolSize: 6,
          connectNulls: true,
          data: Object.keys(years).sort().map(function (y) { return map[y] == null ? null : map[y]; }),
          lineStyle: { width: 2.2, color: palette[i % 4] },
          itemStyle: { color: palette[i % 4] }
        });
      });

      var chart = chartOf('cmpTrend');
      chart.setOption({
        backgroundColor: 'transparent',
        title: {
          text: series.length ? '历年最低位次' : '这几所院校在该省没有历年投档数据',
          left: 0, top: 0,
          textStyle: { color: C.muted, fontSize: 12, fontWeight: 400 }
        },
        grid: { left: 52, right: 20, top: 46, bottom: 24 },
        tooltip: {
          trigger: 'axis',
          backgroundColor: 'rgba(8,13,23,.94)', borderColor: 'rgba(255,255,255,.12)',
          textStyle: { color: C.ink, fontSize: 12 }
        },
        legend: {
          top: 4, right: 0, itemWidth: 9, itemHeight: 9, itemGap: 20,
          textStyle: { color: C.ink2, fontSize: 11.5 }
        },
        xAxis: {
          type: 'category',
          data: Object.keys(years).sort(),
          axisLabel: AXIS_LABEL, axisLine: AXIS_LINE, axisTick: { show: false }
        },
        yAxis: {
          type: 'value', inverse: true, scale: true,
          splitLine: { lineStyle: { color: 'rgba(255,255,255,.05)' } },
          axisLabel: { color: C.muted, fontSize: 11, formatter: kfmt }
        },
        series: series
      }, true);
      setTimeout(function () { chart.resize(); }, 80);
    });
  }

  function tagText(r) {
    var out = [];
    if (Number(r.is985) === 1) out.push('985');
    if (Number(r.is211) === 1) out.push('211');
    if (Number(r.isDyl) === 1) out.push('双一流');
    return out.join(' / ');
  }

  /* ---------------- 数据洞察 ---------------- */
  function loadInsight() {
    api('/api/stats?provinceId=' + state.provinceId + '&year=' + state.year
      + '&subjectId=' + state.subjectId)
      .then(function (body) {
        var d = body.data || {};
        var ov = d.overview || {};

        renderKpis('insKpis', [
          { label: '在招院校', value: fmt(ov.schools), sub: '该省该科类' },
          { label: '招生专业', value: fmt(ov.majors), sub: '去重后', cls: 'accent' },
          { label: '录取记录', value: fmt(ov.total), sub: '专业级明细' },
          { label: '平均分', value: one(ov.avgScore), sub: '最低分 ' + one(ov.minScore) + ' / 最高 ' + one(ov.maxScore), cls: 'teal' }
        ]);

        $('insMeta').textContent = '统计口径：' + state.year + ' 年 · '
          + ((state.subjects.find(function (s) { return Number(s.id) === Number(state.subjectId); }) || {}).subject_name || '')
          + ' · ' + (body.costMs ? '接口耗时 ' + body.costMs + ' ms' : '命中 Redis 缓存');

        drawBatch('chartBatch', d.batch || []);
        drawBand('chartSegment', d.band || []);
        drawMajorTop('chartMajor', d.hotMajor || []);
        drawYear('chartYear', d.trend || []);
      }).catch(function (e) {
        $('insMeta').textContent = '加载失败：' + e.message;
      });
  }

  function chartOf(id) {
    if (!state.maps[id]) state.maps[id] = echarts.init($(id), null, { renderer: 'canvas' });
    return state.maps[id];
  }

  var AXIS_LABEL = { color: C.muted, fontSize: 11 };
  var AXIS_LINE = { lineStyle: { color: C.line } };

  // 位次轴刻度：不到一千给整数，上千用 k，免得出现 0.048k 这种读不懂的刻度
  function kfmt(v) {
    v = Number(v) || 0;
    if (Math.abs(v) >= 10000) return Math.round(v / 1000) + 'k';
    if (Math.abs(v) >= 1000) return (v / 1000).toFixed(1) + 'k';
    return String(Math.round(v));
  }

  /* 批次分布：录取记录按本科批 / 专科批 / 提前批切开，用环形图看结构 */
  function drawBatch(id, rows) {
    var chart = chartOf(id);
    var palette = [C.brand, C.teal, C.amber, C.violet, C.rose, '#5d7391'];
    var data = rows.map(function (r, i) {
      return { name: r.name || '其他', value: Number(r.cnt) || 0, itemStyle: { color: palette[i % palette.length] } };
    });
    var total = data.reduce(function (a, b) { return a + b.value; }, 0);

    chart.setOption({
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'item',
        backgroundColor: 'rgba(8,13,23,.94)', borderColor: 'rgba(255,255,255,.12)',
        textStyle: { color: C.ink, fontSize: 12 },
        formatter: function (p) {
          return p.name + '<br/>' + p.value.toLocaleString('zh-CN') + ' 条 · ' + p.percent + '%';
        }
      },
      legend: {
        orient: 'vertical', right: 8, top: 'center',
        itemWidth: 8, itemHeight: 8, itemGap: 12,
        textStyle: { color: C.ink2, fontSize: 12 },
        formatter: function (name) {
          var it = data.find(function (d) { return d.name === name; });
          return name + '  ' + (it ? it.value.toLocaleString('zh-CN') : '');
        }
      },
      series: [{
        type: 'pie',
        radius: ['52%', '76%'],
        center: ['38%', '50%'],
        avoidLabelOverlap: true,
        padAngle: 2,
        itemStyle: { borderColor: '#0b111d', borderWidth: 2, borderRadius: 4 },
        label: { show: false },
        emphasis: { scale: true, scaleSize: 6 },
        data: data
      }],
      graphic: [{
        type: 'text', left: '30%', top: '46%',
        style: {
          text: total ? total.toLocaleString('zh-CN') : '0',
          fill: C.ink, fontSize: 20, fontWeight: 600,
          fontFamily: 'Consolas, monospace'
        }
      }, {
        type: 'text', left: '31%', top: '56%',
        style: { text: '条记录', fill: C.muted, fontSize: 11 }
      }]
    }, true);
  }

  function drawBar(id, rows, color, seriesName) {
    var chart = chartOf(id);
    chart.setOption({
      backgroundColor: 'transparent',
      grid: { left: 8, right: 34, top: 8, bottom: 8, containLabel: true },
      tooltip: {
        trigger: 'axis', axisPointer: { type: 'shadow' },
        backgroundColor: 'rgba(8,13,23,.94)', borderColor: 'rgba(255,255,255,.12)',
        textStyle: { color: C.ink, fontSize: 12 }
      },
      xAxis: { type: 'value', splitLine: { lineStyle: { color: 'rgba(255,255,255,.05)' } }, axisLabel: AXIS_LABEL },
      yAxis: { type: 'category', data: rows.map(function (r) { return r.name; }), axisLabel: AXIS_LABEL, axisLine: AXIS_LINE, axisTick: { show: false } },
      series: [{
        name: seriesName, type: 'bar', data: rows.map(function (r) { return r.value; }),
        barWidth: '58%',
        itemStyle: {
          borderRadius: [0, 4, 4, 0],
          color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [
            { offset: 0, color: 'rgba(77,141,255,.35)' },
            { offset: 1, color: color }
          ])
        }
      }]
    }, true);
  }

  function drawBand(id, band) {
    var chart = chartOf(id);
    var rows = band.filter(function (r) { return Number(r.band) >= 300; })
      .sort(function (a, b) { return Number(a.band) - Number(b.band); });
    chart.setOption({
      backgroundColor: 'transparent',
      grid: { left: 8, right: 14, top: 18, bottom: 8, containLabel: true },
      tooltip: {
        trigger: 'axis', axisPointer: { type: 'shadow' },
        backgroundColor: 'rgba(8,13,23,.94)', borderColor: 'rgba(255,255,255,.12)',
        textStyle: { color: C.ink, fontSize: 12 }
      },
      xAxis: { type: 'category', data: rows.map(function (r) { return r.band + '分'; }), axisLabel: AXIS_LABEL, axisLine: AXIS_LINE, axisTick: { show: false } },
      yAxis: { type: 'value', splitLine: { lineStyle: { color: 'rgba(255,255,255,.05)' } }, axisLabel: AXIS_LABEL },
      series: [{
        type: 'bar', data: rows.map(function (r) { return r.cnt; }), barWidth: '54%',
        itemStyle: {
          borderRadius: [4, 4, 0, 0],
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: C.brand2 },
            { offset: 1, color: 'rgba(34,211,238,.18)' }
          ])
        }
      }]
    }, true);
  }

  function drawMajorTop(id, rows) {
    var chart = chartOf(id);
    var data = rows.slice(0, 15).reverse();
    chart.setOption({
      backgroundColor: 'transparent',
      grid: { left: 8, right: 40, top: 8, bottom: 8, containLabel: true },
      tooltip: {
        trigger: 'axis', axisPointer: { type: 'shadow' },
        backgroundColor: 'rgba(8,13,23,.94)', borderColor: 'rgba(255,255,255,.12)',
        textStyle: { color: C.ink, fontSize: 12 }
      },
      xAxis: { type: 'value', splitLine: { lineStyle: { color: 'rgba(255,255,255,.05)' } }, axisLabel: AXIS_LABEL },
      yAxis: { type: 'category', data: data.map(function (r) { return r.name; }), axisLabel: AXIS_LABEL, axisLine: AXIS_LINE, axisTick: { show: false } },
      series: [{
        type: 'bar', data: data.map(function (r) { return r.cnt; }), barWidth: '56%',
        itemStyle: {
          borderRadius: [0, 4, 4, 0],
          color: new echarts.graphic.LinearGradient(0, 0, 1, 0, [
            { offset: 0, color: 'rgba(245,165,36,.3)' },
            { offset: 1, color: C.amber }
          ])
        }
      }]
    }, true);
  }

  function drawYear(id, trend) {
    var chart = chartOf(id);
    var rows = trend.slice().sort(function (a, b) { return a.yr - b.yr; });
    chart.setOption({
      backgroundColor: 'transparent',
      grid: { left: 8, right: 20, top: 22, bottom: 8, containLabel: true },
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'rgba(8,13,23,.94)', borderColor: 'rgba(255,255,255,.12)',
        textStyle: { color: C.ink, fontSize: 12 }
      },
      xAxis: { type: 'category', data: rows.map(function (r) { return r.yr; }), axisLabel: AXIS_LABEL, axisLine: AXIS_LINE, axisTick: { show: false } },
      yAxis: { type: 'value', splitLine: { lineStyle: { color: 'rgba(255,255,255,.05)' } }, axisLabel: AXIS_LABEL },
      series: [{
        type: 'line', smooth: true, symbolSize: 7,
        data: rows.map(function (r) { return r.cnt; }),
        lineStyle: { color: C.teal, width: 2.4, shadowColor: 'rgba(45,212,191,.45)', shadowBlur: 12 },
        itemStyle: { color: C.teal, borderColor: '#0b111d', borderWidth: 2 },
        areaStyle: {
          color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
            { offset: 0, color: 'rgba(45,212,191,.26)' },
            { offset: 1, color: 'rgba(45,212,191,0)' }
          ])
        }
      }]
    }, true);
  }

  /* ---------------- AI 顾问 ---------------- */
  function ask() {
    var q = $('aiQuestion').value.trim() || '帮我看看这个位次能报哪些学校';
    var payload = {
      question: q,
      provinceId: state.provinceId,
      year: state.year,
      subjectId: state.subjectId,
      rankNo: Number($('aiRank').value) || null,
      score: Number($('aiScore').value) || null
    };
    if (!payload.rankNo && !payload.score) {
      $('aiAnswer').innerHTML = '<p class="placeholder">位次和分数至少填一个。</p>';
      return;
    }

    $('btnAsk').disabled = true;
    $('aiMeta').textContent = '正在检索候选…';
    $('aiAnswer').innerHTML = '<p class="placeholder">稍等，正在从库里挑候选并生成建议…</p>';

    api('/api/ai/consult', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json;charset=UTF-8' },
      body: JSON.stringify(payload)
    }).then(function (body) {
      var d = body.data || {};
      $('aiAnswer').innerHTML = '<p>' + esc(d.answer || '（没有返回内容）').replace(/\n/g, '<br/>') + '</p>';
      var basisTxt = d.basis === 'LLM' ? '模型生成' : '本地规则+知识库';
      $('aiMeta').textContent = '候选 ' + (d.candidates || 0) + ' 条 · 依据 ' + basisTxt + ' · ' + (body.costMs || d.costMs || 0) + ' ms';
      loadAiStatus();
    }).catch(function (e) {
      $('aiAnswer').innerHTML = '<p class="placeholder">调用失败：' + esc(e.message) + '</p>';
      $('aiMeta').textContent = '';
    }).then(function () {
      $('btnAsk').disabled = false;
    });
  }

  /* ---------------- AI 三模式：知识库问答 RAG / 数据问答 NL2SQL / 方案讲评 ---------------- */
  var AI_MODE_PANE = { consult: 'aiPaneConsult', rag: 'aiPaneRag', nl2sql: 'aiPaneNl2sql' };
  var BASIS_LABEL = { LLM: '大模型生成', KB_EXTRACT: '知识库摘录', RULE: '本地规则', RULE_KB: '规则 + 知识库' };

  function loadAiStatus() {
    var el = $('aiStatus');
    if (!el) return;
    api('/api/ai/status').then(function (body) {
      var d = body.data || {};
      el.className = 'ai-status';
      var txt;
      if (!d.configured) {
        el.classList.add('is-off');
        txt = '未配置大模型 · 本地兜底';
      } else if (d.state === 'ERROR') {
        el.classList.add('is-err');
        txt = '模型异常 · 已自动兜底';
      } else if (d.state === 'OK') {
        el.classList.add('is-ok');
        txt = '模型可用 · ' + (d.model || 'LLM');
      } else {
        txt = '模型已配置 · ' + (d.model || 'LLM');
      }
      el.innerHTML = '<i></i>' + esc(txt);
      el.title = d.lastError ? ('最近错误：' + d.lastError)
        : (d.state === 'UNTESTED' ? '尚未发起模型调用' : '最近一次模型调用成功');
    }).catch(function () {
      el.className = 'ai-status is-off';
      el.innerHTML = '<i></i>模型状态未知';
    });
  }

  function renderNlTrace(trace) {
    var el = $('nl2sqlTrace');
    if (!el) return;
    if (!trace || !trace.length) { el.style.display = 'none'; el.innerHTML = ''; return; }
    el.style.display = '';
    el.innerHTML = '<div class="trace-wrap"><div class="panel-head"><h3>执行轨迹</h3>'
      + '<span class="tip">意图解析 → SQL → 只读执行 → 图表</span></div>'
      + trace.map(function (s) {
        return '<div class="trace-item"><span class="trace-no">' + (s.step || '') + '</span>'
          + '<div class="trace-main"><b>' + esc(s.title || s.tool || '') + '</b>'
          + '<span class="trace-tool">' + esc(s.tool || '') + '</span>'
          + '<span class="tag">' + esc(s.status || '') + '</span>'
          + '<div class="trace-detail">' + esc(s.detail || '') + '</div></div>'
          + '<span class="trace-ms">' + (s.costMs || 0) + ' ms</span></div>';
      }).join('') + '</div>';
  }

  function switchAiMode(mode) {
    if (!AI_MODE_PANE[mode]) return;
    Array.prototype.forEach.call(document.querySelectorAll('#aiModes .ai-mode'), function (b) {
      b.classList.toggle('is-on', b.getAttribute('data-ai-mode') === mode);
    });
    Object.keys(AI_MODE_PANE).forEach(function (k) {
      $(AI_MODE_PANE[k]).classList.toggle('is-on', k === mode);
    });
    if (mode === 'nl2sql' && state.maps.nl2sqlChart) setTimeout(function () { state.maps.nl2sqlChart.resize(); }, 60);
  }

  function bindAiModes() {
    if (!$('aiModes')) return;
    $('aiModes').addEventListener('click', function (e) {
      var b = e.target.closest('.ai-mode');
      if (b) switchAiMode(b.getAttribute('data-ai-mode'));
    });
    $('aiPaneRag').addEventListener('click', function (e) {
      var s = e.target.closest('[data-rag-sample]');
      if (s) { $('ragQuestion').value = s.getAttribute('data-rag-sample'); ragAsk(); }
    });
    $('btnRagAsk').addEventListener('click', ragAsk);
    $('aiPaneNl2sql').addEventListener('click', function (e) {
      var s = e.target.closest('[data-nl-sample]');
      if (s) { $('nl2sqlQuestion').value = s.getAttribute('data-nl-sample'); nl2sqlAsk(); }
    });
    $('btnNl2Ask').addEventListener('click', nl2sqlAsk);
    $('aiStatus').addEventListener('click', loadAiStatus);
  }

  function ragAsk() {
    var q = $('ragQuestion').value.trim();
    if (!q) { $('ragAnswer').innerHTML = '<p class="placeholder">先写一个问题。</p>'; return; }
    var btn = $('btnRagAsk');
    btn.disabled = true;
    $('ragMeta').textContent = '检索知识库中…';
    $('ragAnswer').innerHTML = '<p class="placeholder">正在从 kb_chunk 检索相关片段并生成回答…</p>';
    $('ragSources').innerHTML = '';
    planApi('POST', '/api/ai/rag', { question: q }).then(function (body) {
      var d = body.data || {};
      var src = d.sources || [];
      $('ragMeta').textContent = (BASIS_LABEL[d.basis] || d.basis || '') + ' · ' + src.length + ' 段 · ' + (d.costMs || 0) + ' ms'
        + (d.tokenIn ? ' · token ' + d.tokenIn + '/' + d.tokenOut : '');
      $('ragAnswer').innerHTML = '<p>' + esc(d.answer || '（没有返回内容）').replace(/\n/g, '<br/>') + '</p>';
      $('ragSources').innerHTML = src.length ? '<div class="panel-head" style="margin-top:12px"><h3>召回片段</h3><span class="tip">按相关度排序</span></div>' + src.map(function (s, i) {
        return '<div class="src-item"><b>' + (i + 1) + '. ' + esc(s.title || ('文档#' + s.docId)) + '</b>'
          + '<span class="tag">' + esc(s.category || '') + '</span>'
          + '<span class="tag">相关度 ' + (Number(s.score) || 0).toFixed(3) + '</span>'
          + '<div style="margin-top:5px">' + esc(s.snippet || '') + '</div></div>';
      }).join('') : '';
      loadAiStatus();
    }).catch(function (e) {
      $('ragAnswer').innerHTML = '<p class="placeholder">调用失败：' + esc(e.message) + '</p>';
      $('ragMeta').textContent = '';
    }).then(function () { btn.disabled = false; });
  }

  function renderNlTable(columns, rows) {
    if (!rows.length) {
      $('nl2sqlTableWrap').style.display = '';
      $('nl2sqlTableWrap').innerHTML = '<p class="hint">查询没有返回数据行。</p>';
      return;
    }
    var cols = columns.length ? columns : Object.keys(rows[0]);
    var head = cols.map(function (c) { return '<th>' + esc(c) + '</th>'; }).join('');
    var body = rows.map(function (r) {
      return '<tr>' + cols.map(function (c) {
        var v = r[c];
        return '<td>' + (v == null ? '—' : esc(String(v))) + '</td>';
      }).join('') + '</tr>';
    }).join('');
    $('nl2sqlTableWrap').style.display = '';
    $('nl2sqlTableWrap').innerHTML = '<div class="tbl-wrap"><table class="tbl small"><thead><tr>' + head + '</tr></thead><tbody>' + body + '</tbody></table></div>';
  }

  function renderNlChart(d) {
    var c = d.chart || {};
    var rows = d.rows || [];
    var cols = d.columns || [];
    var type = c.type || 'table';
    var x = c.x, y = c.y;
    if (type === 'table' || rows.length < 2 || cols.indexOf(x) < 0 || cols.indexOf(y) < 0) return;
    var el = $('nl2sqlChart');
    el.style.display = '';
    if (state.maps.nl2sqlChart) { try { state.maps.nl2sqlChart.dispose(); } catch (err) {} }
    state.maps.nl2sqlChart = echarts.init(el, null, { renderer: 'canvas' });
    var names = rows.map(function (r) { return String(r[x] == null ? '' : r[x]); });
    var vals = rows.map(function (r) { return Number(r[y]) || 0; });
    var option;
    if (type === 'pie') {
      option = {
        color: [C.brand, C.brand2, C.teal, C.amber, C.violet, C.rose, '#60a5fa', '#f472b6'],
        tooltip: { trigger: 'item', formatter: '{b}：{c}（{d}%）' },
        legend: { type: 'scroll', bottom: 0, textStyle: { color: C.ink2, fontSize: 11 } },
        series: [{ type: 'pie', radius: ['38%', '66%'], center: ['50%', '45%'], data: rows.map(function (r, i) { return { name: names[i], value: vals[i] }; }), label: { color: C.ink2, fontSize: 11 } }]
      };
    } else {
      option = {
        grid: { left: 56, right: 24, top: 24, bottom: 56 },
        tooltip: { trigger: 'axis' },
        xAxis: { type: 'category', data: names, axisLabel: { color: C.ink2, fontSize: 11, interval: 0, rotate: names.length > 8 ? 30 : 0 }, axisLine: { lineStyle: { color: C.line } } },
        yAxis: { type: 'value', axisLabel: { color: C.ink2, fontSize: 11 }, splitLine: { lineStyle: { color: C.line } } },
        series: [{
          name: y, type: type === 'line' ? 'line' : 'bar', smooth: type === 'line', symbolSize: 6,
          data: vals, barMaxWidth: 34,
          itemStyle: { color: type === 'line' ? C.brand2 : C.brand, borderRadius: type === 'line' ? 0 : [4, 4, 0, 0] },
          lineStyle: { width: 2 }
        }]
      };
    }
    state.maps.nl2sqlChart.setOption(option, true);
  }

  function nl2sqlAsk() {
    var q = $('nl2sqlQuestion').value.trim();
    if (!q) { $('nl2sqlAnswer').innerHTML = '<p class="placeholder">先写一个问题。</p>'; return; }
    var btn = $('btnNl2Ask');
    btn.disabled = true;
    $('nl2sqlMeta').textContent = '正在生成 SQL…';
    $('nl2sqlAnswer').innerHTML = '<p class="placeholder">正在解析问题、校验 SQL 并执行…</p>';
    $('nl2sqlSql').style.display = 'none';
    $('nl2sqlChart').style.display = 'none';
    $('nl2sqlTableWrap').style.display = 'none';
    renderNlTrace([]);
    if (state.maps.nl2sqlChart) { try { state.maps.nl2sqlChart.dispose(); } catch (err) {} delete state.maps.nl2sqlChart; }
    planApi('POST', '/api/ai/nl2sql', { question: q }).then(function (body) {
      var d = body.data || {};
      var safety = d.safety || {};
      $('nl2sqlMeta').textContent = (BASIS_LABEL[d.basis] || d.basis || '') + ' · ' + (d.rowCount || 0) + ' 行 · '
        + (d.costMs || 0) + ' ms' + (safety.account ? ' · 只读账号 ' + safety.account : '')
        + (d.fallbackReason ? ' · 模型回退' : '');
      $('nl2sqlAnswer').innerHTML = '<p>' + esc(d.explain || '') + '</p>';
      if (d.sql) {
        $('nl2sqlSql').textContent = d.sql;
        $('nl2sqlSql').style.display = '';
      }
      renderNlTrace(d.trace || []);
      renderNlTable(d.columns || [], d.rows || []);
      renderNlChart(d);
      loadAiStatus();
    }).catch(function (e) {
      $('nl2sqlAnswer').innerHTML = '<p class="placeholder">调用失败：' + esc(e.message) + '</p>';
      $('nl2sqlMeta').textContent = '';
    }).then(function () { btn.disabled = false; });
  }

  function aiReview() {
    var p = planState.current;
    if (!p) return;
    var btn = $('btnAiReview');
    btn.disabled = true;
    $('planReviewBox').style.display = '';
    $('planReviewMeta').textContent = '正在统计冲稳保结构…';
    $('planReviewBody').innerHTML = '<p class="placeholder">正在统计结构并生成讲评…</p>';
    planApi('POST', '/api/ai/plan-review', { planId: p.id }).then(function (body) {
      var d = body.data || {};
      var t = d.tiers || {};
      var risks = d.risks || [];
      $('planReviewMeta').textContent = (BASIS_LABEL[d.basis] || d.basis || '') + ' · ' + (d.costMs || 0) + ' ms';
      var html = '<p><b>结构统计</b>：冲 ' + (t.CHONG || 0) + ' / 稳 ' + (t.WEN || 0) + ' / 保 ' + (t.BAO || 0)
        + '，共 ' + (d.itemCount || 0) + ' 条，平均估算概率 '
        + (d.avgProbability == null ? '—' : Number(d.avgProbability).toFixed(1) + '%') + '</p>';
      html += '<p><b>风险提示</b>：' + (risks.length ? risks.map(esc).join('；') : esc(d.summary || '未发现明显结构风险')) + '</p>';
      html += '<p><b>讲评</b>：' + esc(d.review || '').replace(/\n/g, '<br/>') + '</p>';
      $('planReviewBody').innerHTML = html;
      loadAiStatus();
    }).catch(function (e) {
      $('planReviewBody').innerHTML = '<p class="placeholder">讲评失败：' + esc(e.message) + '</p>';
      $('planReviewMeta').textContent = '';
    }).then(function () { btn.disabled = false; });
  }

  /* ---------------- 系统状态 ---------------- */
  function loadSys() {
    api('/api/cache').then(function (body) {
      var d = body.data || {};
      var c = d.cache || {};
      var rate = parseFloat(String(c.hitRate || '0').replace('%', '')) || 0;

      renderKpis('sysKpis', [
        { label: '缓存命中率', value: one(rate) + '%', sub: 'Redis 累计', cls: 'accent' },
        { label: '缓存键数量', value: fmt(c.keys), sub: 'gk:* 前缀' },
        { label: '命中 / 未命中', value: fmt(c.hits) + ' / ' + fmt(c.misses), sub: 'keyspace 计数' },
        { label: '样本 TTL', value: fmt(d.sampleTtlSeconds) + 's', sub: '随机抽一个统计键', cls: 'teal' }
      ]);

      var keys = c.keyList || [];
      var byPrefix = { stats: 0, reco: 0, school: 0, other: 0 };
      keys.forEach(function (k) {
        if (k.indexOf('gk:stats') === 0) byPrefix.stats++;
        else if (k.indexOf('gk:reco') === 0) byPrefix.reco++;
        else if (k.indexOf('gk:school') === 0) byPrefix.school++;
        else byPrefix.other++;
      });
      var maxKeys = Math.max(1, byPrefix.stats, byPrefix.reco, byPrefix.school);
      var rows = [
        { name: 'stats 统计聚合', n: byPrefix.stats, ttl: '10 分钟' },
        { name: 'reco 推荐结果', n: byPrefix.reco, ttl: '3 分钟' },
        { name: 'school 院校查询', n: byPrefix.school, ttl: '10 分钟' },
        { name: '其他键', n: byPrefix.other, ttl: '—' }
      ];
      $('cacheList').innerHTML = rows.map(function (r) {
        return '<div class="cache-row">'
          + '<span>' + esc(r.name) + '</span>'
          + '<span class="cache-bar"><i style="width:' + Math.max(2, r.n / maxKeys * 100) + '%"></i></span>'
          + '<span class="c-val">' + r.n + ' 个</span>'
          + '</div>';
      }).join('');
      $('cacheHint').textContent = '命中 ' + fmt(c.hits) + ' 次 / 未命中 ' + fmt(c.misses)
        + ' 次，样本键剩余 ' + fmt(d.sampleTtlSeconds) + ' 秒';
    }).catch(function () {
      $('cacheHint').textContent = '缓存接口不可用';
      $('cacheList').innerHTML = '<p class="hint">Redis 没起来，重启服务后这里会有数据。</p>';
    });

    api('/api/sys/tables').then(function (body) {
      var d = body.data || {};
      var size = d.size || {};
      var tables = d.tables || [];

      $('sysKpis').insertAdjacentHTML('beforeend', [
        { label: '全库行数', value: fmt(size.totalWan) + ' 万', sub: 'information_schema 估算' },
        { label: '库体积', value: one(size.totalGb) + ' GB', sub: '数据 + 索引' }
      ].map(function (k) {
        return '<div class="kpi"><div class="k-label">' + esc(k.label) + '</div>'
          + '<div class="k-value">' + esc(k.value) + '</div>'
          + '<div class="k-sub">' + esc(k.sub) + '</div></div>';
      }).join(''));

      var used = tables.filter(function (t) { return Number(t.rows) > 0; });
      var idle = tables.length - used.length;

      $('sysTableBody').innerHTML = used.length ? used.map(function (t) {
        return '<tr><td class="strong">' + esc(t.name) + '</td>'
          + '<td class="num" style="text-align:right">' + fmt(t.rows) + '</td>'
          + '<td class="num" style="text-align:right">' + one(t.dataMb) + '</td>'
          + '<td class="num" style="text-align:right">' + one(t.indexMb) + '</td></tr>';
      }).join('') : '<tr><td class="empty" colspan="4">没有返回表清单</td></tr>';

      $('sysTableHint').textContent = '共 ' + tables.length + ' 张表，这里列出有数据的 '
        + used.length + ' 张' + (idle ? '，另有 ' + idle + ' 张为预留（日志、字典、志愿单等），暂未写入' : '')
        + '。* 行数取 InnoDB 的统计估算，与实际 count 会有一两个百分点出入。';
    }).catch(function () {
      $('sysTableBody').innerHTML = '<tr><td class="empty" colspan="4">表清单接口不可用</td></tr>';
    });

    $('sysNotes').innerHTML = [
      ['星型模型', '院校、专业、批次、省份、科类、一分一段作维度，四张事实表挂数字外键，避免大表存字符串。'],
      ['按年分区', '主表按 dt_year 做 RANGE 分区，查单个年份只扫一个分区，执行计划里能看到 partitions 收敛。'],
      ['覆盖索引', '推荐查询走 (province_id, dt_year, subject_id, min_rank) 复合索引，实测比全表扫快一个数量级。'],
      ['聚合改写', '统计接口先按数字外键 GROUP BY 再 JOIN 维表取名，避免在 300 万行上做字符串分组。'],
      ['两级缓存', 'Spring Cache + Redis，统计类十分钟、推荐类三分钟，改完数据要 flushdb。']
    ].map(function (n) {
      return '<div class="note"><h4>' + esc(n[0]) + '</h4><p>' + esc(n[1]) + '</p></div>';
    }).join('');
  }

  /* ---------------- 事件绑定 ---------------- */
  function bind() {
    bindPlans();
    bindAiModes();
    $('nav').addEventListener('click', function (e) {
      var btn = e.target.closest('.nav-item');
      if (btn) switchTab(btn.getAttribute('data-tab'));
    });

    // 左上角头像：点头像展开用户切换面板
    $('brandUser').addEventListener('click', function (e) {
      e.stopPropagation();
      var pop = $('userPop');
      $('upMsg').textContent = '';
      pop.hidden = !pop.hidden;
    });
    $('userPop').addEventListener('click', function (e) {
      e.stopPropagation();
      var b = e.target.closest('[data-switch-user]');
      if (b) {
        switchUser(b.getAttribute('data-switch-user'), b.getAttribute('data-pwd'));
        return;
      }
      if (e.target.closest('#upLogout')) {
        $('userPop').hidden = true;
        doLogout();
        return;
      }
      if (e.target.closest('#upGotoLogin')) {
        $('userPop').hidden = true;
        if (planState.user) doLogout();
        switchTab('plans');
        if ($('loginUser')) $('loginUser').focus();
      }
    });

    $('mapProvince').addEventListener('change', function () {
      state.provinceId = Number(this.value);
      syncSelects();
      loadYears(state.provinceId).then(function () { loadMap(); loadBadges(); });
    });
    $('mapSubject').addEventListener('change', function () {
      state.subjectId = Number(this.value);
      loadMap();
      loadBadges();
    });

    $('btnSearch').addEventListener('click', function () { loadSchools(1); });
    $('scKeyword').addEventListener('keydown', function (e) {
      if (e.key === 'Enter') loadSchools(1);
    });
    ['scProvince', 'scType', 'scLevel', 'scNature', 'scTag', 'scSort'].forEach(function (id) {
      $(id).addEventListener('change', function () { loadSchools(1); });
    });
    $('scBody').addEventListener('change', function (e) {
      var box = e.target.closest('.pick');
      if (!box) return;
      var id = box.getAttribute('data-pick');
      if (box.checked) {
        var n = Object.keys(state.picked).length;
        if (n >= 4) {
          box.checked = false;
          $('scCount').textContent = '最多同时对比 4 所，先取消一个';
          return;
        }
        var row = state.rows.find(function (r) { return String(r.id) === id; });
        if (row) state.picked[id] = row;
      } else {
        delete state.picked[id];
      }
      updateCompareBtn();
    });
    $('btnCompare').addEventListener('click', openCompare);

    $('scPager').addEventListener('click', function (e) {
      var b = e.target.closest('button[data-page]');
      if (b && !b.disabled) loadSchools(Number(b.getAttribute('data-page')));
    });

    $('insProvince').addEventListener('change', function () {
      state.provinceId = Number(this.value);
      syncSelects();
      loadYears(state.provinceId).then(function () { loadInsight(); loadBadges(); });
    });
    $('insYear').addEventListener('change', function () {
      state.year = Number(this.value);
      loadInsight();
      loadBadges();
    });
    $('insSubject').addEventListener('change', function () {
      state.subjectId = Number(this.value);
      loadInsight();
      loadBadges();
    });

    $('aiProvince').addEventListener('change', function () {
      state.provinceId = Number(this.value);
      syncSelects();
      loadYears(state.provinceId);
    });
    $('aiSubject').addEventListener('change', function () {
      state.subjectId = Number(this.value);
    });
    $('btnAsk').addEventListener('click', ask);

    // 院校名点击：院校表格、地图右侧列表都走这里
    document.addEventListener('click', function (e) {
      if (!e.target.closest('#userPop') && !e.target.closest('#brandUser')) {
        var pop = $('userPop');
        if (pop) pop.hidden = true;
      }
      var t = e.target.closest('[data-school]');
      if (t && t.getAttribute('data-school')) {
        openSchool(Number(t.getAttribute('data-school')));
        return;
      }
      if (e.target.closest('[data-close]')) closeModal();
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') {
        closeModal();
        if ($('userPop')) $('userPop').hidden = true;
      }
    });

    window.addEventListener('resize', function () {
      Object.keys(state.maps).forEach(function (k) { state.maps[k].resize(); });
    });
  }


  /* ============================================================
     我的方案：登录 / 档案 / 方案事务与乐观锁 / 教师管理员视图
     ============================================================ */
  var PLAN_ROLE = { STUDENT: '考生', TEACHER: '教师', ADMIN: '管理员' };
  var PLAN_STATUS = { 1: '草稿', 2: '已提交', 3: '已归档' };
  var TIER_LABEL = { CHONG: '冲', WEN: '稳', BAO: '保' };
  var planState = { user: null, plans: [], current: null, editItems: [], loaded: false };

  function planToken() { return localStorage.getItem('gk_token') || ''; }
  function planHeaders(extra) {
    var h = extra || {};
    if (planToken()) h['Authorization'] = 'Bearer ' + planToken();
    return h;
  }
  function planApi(method, url, body) {
    var opts = { method: method, headers: planHeaders(body == null ? {} : { 'Content-Type': 'application/json' }) };
    if (body != null) opts.body = JSON.stringify(body);
    return api(url, opts);
  }
  function statusPill(st) {
    var n = Number(st);
    return '<span class="st-plan st-' + n + '">' + (PLAN_STATUS[n] || ('状态' + n)) + '</span>';
  }
  function planRowBtns(p) {
    var s = '<button class="btn btn-ghost btn-xs" data-plan-open="' + p.id + '">查看</button>';
    if (Number(p.status) === 1) {
      s += '<button class="btn btn-primary btn-xs" data-plan-submit="' + p.id + '">提交</button>';
    }
    s += '<button class="btn btn-ghost btn-xs" data-plan-clone="' + p.id + '">克隆</button>';
    if (Number(p.status) === 1) {
      s += '<button class="btn btn-ghost btn-xs" data-plan-del="' + p.id + '">删除</button>';
    }
    return s;
  }

  /* 左上角头像：显示当前登录用户，点开可切换用户 */
  function renderBrandUser(user) {
    var av = $('brandAvatar'), name = $('brandName'), sub = $('brandSub');
    if (!av) return;
    var u = user || planState.user;
    if (u && u.username) {
      var nm = u.realName || u.username;
      av.textContent = nm.charAt(0);
      av.className = 'avatar ' + (u.role === 'TEACHER' ? 'is-teacher' : u.role === 'ADMIN' ? 'is-admin' : 'is-student');
      name.textContent = nm;
      sub.textContent = (PLAN_ROLE[u.role] || u.role || '') + ' · 点击切换';
    } else {
      av.textContent = '游';
      av.className = 'avatar is-guest';
      name.textContent = '未登录';
      sub.textContent = '点击选择用户';
    }
    Array.prototype.forEach.call(document.querySelectorAll('#userPop .up-item'), function (b) {
      b.classList.toggle('is-cur', !!(u && b.getAttribute('data-switch-user') === u.username));
    });
    if ($('upLogout')) $('upLogout').style.display = (u && u.username) ? '' : 'none';
  }

  function showLoggedOut() {
    $('planLoginPanel').style.display = '';
    $('planApp').style.display = 'none';
  }
  function showLoggedIn() {
    var u = planState.user || {};
    $('planLoginPanel').style.display = 'none';
    $('planApp').style.display = '';
    $('whoami').textContent = (u.realName || u.username || '—') + '（' + (u.username || '') + '）';
    $('roleTag').textContent = PLAN_ROLE[u.role] || u.role || '';
    var staff = u.role === 'TEACHER' || u.role === 'ADMIN';
    $('staffPanel').style.display = staff ? '' : 'none';
    $('adminPanel').style.display = u.role === 'ADMIN' ? '' : 'none';
  }

  // 登录/注册/切换用户后统一走这里：刷新头像、方案页各区块
  function enterPlanApp() {
    planState.loaded = true;
    renderBrandUser();
    showLoggedIn();
    loadProfileForm();
    loadPlans();
    loadStaffAndAdmin();
  }

  function switchUser(username, password) {
    $('upMsg').textContent = '正在切换用户…';
    planApi('POST', '/api/auth/login', { username: username, password: password }).then(function (body) {
      var d = body.data;
      localStorage.setItem('gk_token', d.token);
      planState.user = d;
      planState.current = null;
      planState.editItems = [];
      $('planDetailPanel').style.display = 'none';
      $('staffDetail').style.display = 'none';
      $('staffDetail').innerHTML = '';
      $('userPop').hidden = true;
      $('upMsg').textContent = '';
      $('loginHint').textContent = '已切换为：' + (d.realName || d.username) + '（' + (PLAN_ROLE[d.role] || d.role) + '）';
      enterPlanApp();
    }).catch(function (e) {
      $('upMsg').textContent = '切换失败：' + e.message;
    });
  }

  function fillPfProvinces() {
    var el = $('pfProvince'); if (!el) return;
    el.innerHTML = (state.provinces || []).map(function (p) {
      return '<option value="' + p.id + '">' + esc(p.name) + '</option>';
    }).join('');
  }
  function ensurePlanOptions() {
    if (state.provinces && state.provinces.length) { fillPfProvinces(); return Promise.resolve(); }
    return api('/api/schools/options').then(function (body) {
      state.provinces = (body.data || {}).provinces || [];
      fillPfProvinces();
    });
  }
  function loadPfYears(provinceId) {
    return api('/api/options?provinceId=' + provinceId).then(function (body) {
      var d = body.data || {};
      var years = (d.years || []).slice().reverse();
      var subs = d.subjects || [];
      state.pfYears = years; state.pfSubjects = subs;
      $('pfYear').innerHTML = years.map(function (y) { return '<option value="' + y + '">' + y + ' 年</option>'; }).join('') || '<option value="">无数据</option>';
      $('pfSubject').innerHTML = subs.map(function (x) { return '<option value="' + x.id + '">' + esc(x.subject_name) + '</option>'; }).join('') || '<option value="">无数据</option>';
      if (years.length) $('pfYear').value = years[0];
      return true;
    });
  }

  function loadProfileForm() {
    ensurePlanOptions().then(function () {
      var prov = $('pfProvince');
      if (!prov.value) prov.value = state.provinceId || 24;
      return loadPfYears(prov.value || 24);
    }).then(function () {
      return planApi('GET', '/api/profile');
    }).then(function (body) {
      var p = body.data;
      if (p) {
        $('pfProvince').value = p.provinceId;
        return loadPfYears(p.provinceId).then(function () {
          $('pfYear').value = p.examYear;
          $('pfSubject').value = p.subjectId;
          $('pfScore').value = p.score;
          $('pfRank').value = p.rankNo || '';
          $('pfCity').value = p.cityPref || '';
          $('pfMajor').value = p.majorPref || '';
          $('profileHint').textContent = '已加载档案：' + p.provinceName + ' · ' + p.examYear + ' 年 · ' + p.subjectName + ' · ' + p.score + ' 分 · 位次 ' + (p.rankNo || '—');
        });
      }
      $('profileHint').textContent = '还没有档案，填好分数后点“保存档案”，位次可由一分一段表自动换算。';
    }).catch(function (e) {
      $('profileHint').textContent = '加载档案失败：' + e.message;
    });
  }

  function previewRank() {
    var score = Number($('pfScore').value);
    var provinceId = Number($('pfProvince').value);
    var year = Number($('pfYear').value);
    var subjectId = Number($('pfSubject').value);
    if (!score || !provinceId || !year || !subjectId) return;
    api('/api/profile/rank?provinceId=' + provinceId + '&year=' + year + '&subjectId=' + subjectId + '&score=' + score)
      .then(function (body) {
        var rk = (body.data || {}).rankNo;
        if (rk) {
          $('pfRank').value = rk;
          $('profileHint').textContent = '按一分一段表换算：' + score + ' 分 → 位次 ' + fmt(rk) + '（可手动改成更准的位次）';
        } else {
          $('profileHint').textContent = '该省该年没有一分一段数据，无法自动换算，请手动填写位次。';
        }
      }).catch(function () {});
  }

  function doLogin() {
    var u = $('loginUser').value.trim(), p = $('loginPass').value;
    if (!u || !p) { $('loginHint').textContent = '请先填账号和密码'; return; }
    planApi('POST', '/api/auth/login', { username: u, password: p }).then(function (body) {
      var d = body.data;
      localStorage.setItem('gk_token', d.token);
      planState.user = d;
      $('loginHint').textContent = '登录成功：' + (d.realName || d.username) + '（' + (PLAN_ROLE[d.role] || d.role) + '）';
      enterPlanApp();
    }).catch(function (e) { $('loginHint').textContent = '登录失败：' + e.message; });
  }

  function doRegister() {
    var u = $('loginUser').value.trim(), p = $('loginPass').value;
    if (!u || !p) { $('loginHint').textContent = '注册需要在上面填账号和密码（至少 6 位）'; return; }
    planApi('POST', '/api/auth/register', { username: u, password: p, realName: '新考生' }).then(function (body) {
      var d = body.data;
      localStorage.setItem('gk_token', d.token);
      planState.user = d;
      $('loginHint').textContent = '注册成功并已登录：' + d.username + '（考生）';
      enterPlanApp();
    }).catch(function (e) { $('loginHint').textContent = '注册失败：' + e.message; });
  }

  function doLogout() {
    localStorage.removeItem('gk_token');
    planState.user = null; planState.plans = []; planState.current = null; planState.editItems = []; planState.loaded = false;
    renderBrandUser(null);
    showLoggedOut();
    $('loginHint').textContent = '已退出登录。';
  }

  function saveProfile() {
    var score = Number($('pfScore').value);
    if (!score || score <= 0) { $('profileHint').textContent = '请先填一个有效分数'; return; }
    var body = {
      examYear: Number($('pfYear').value), provinceId: Number($('pfProvince').value),
      subjectId: Number($('pfSubject').value), score: score,
      rankNo: $('pfRank').value ? Number($('pfRank').value) : null,
      cityPref: $('pfCity').value.trim(), majorPref: $('pfMajor').value.trim()
    };
    planApi('PUT', '/api/profile', body).then(function (b) {
      var d = b.data;
      $('pfRank').value = d.rankNo || '';
      var prefTxt = '偏好：城市 ' + (d.cityPref || '不限') + ' · 专业 ' + (d.majorPref || '不限');
      $('profileHint').textContent = '档案已保存：' + d.provinceName + ' · ' + d.examYear + ' 年 · ' + d.subjectName + ' · ' + d.score + ' 分 · 位次 ' + fmt(d.rankNo) + ' · ' + prefTxt;
    }).catch(function (e) { $('profileHint').textContent = '保存失败：' + e.message; });
  }

  function genPlan() {
    var score = Number($('pfScore').value);
    if (!score || score <= 0) { $('profileHint').textContent = '请先填分数（或先保存档案）'; return; }
    $('profileHint').textContent = '正在调用推荐引擎生成方案（一个事务写主表与明细）…';
    planApi('POST', '/api/plans/generate', {
      provinceId: Number($('pfProvince').value), year: Number($('pfYear').value),
      subjectId: Number($('pfSubject').value), score: score,
      rankNo: $('pfRank').value ? Number($('pfRank').value) : null, perTier: 4,
      cityPref: $('pfCity').value.trim(), majorPref: $('pfMajor').value.trim()
    }).then(function (b) {
      var d = b.data;
      var prefNote = d.prefNote ? '（' + d.prefNote + '）' : '';
      $('profileHint').textContent = '已生成方案 ' + d.planNo + '：共 ' + d.itemCount + ' 条（冲稳保各 4 条）'
        + prefNote + '，状态草稿，version=' + d.version;
      return loadPlans().then(function () { return openPlan(d.id); });
    }).catch(function (e) { $('profileHint').textContent = '生成失败：' + e.message; });
  }

  function loadPlans() {
    if (!planState.user) return Promise.resolve();
    return planApi('GET', '/api/plans').then(function (body) {
      var list = body.data || [];
      planState.plans = list;
      $('planCount').textContent = list.length + ' 份方案';
      $('planBody').innerHTML = list.length ? list.map(function (p) {
        return '<tr>'
          + '<td>' + esc(p.planNo) + '</td>'
          + '<td title="' + esc(p.title) + '">' + esc(p.title) + '</td>'
          + '<td>' + esc(p.provinceName) + ' · ' + p.examYear + ' · ' + esc(p.subjectName) + '</td>'
          + '<td style="text-align:right">' + fmt(p.score) + '</td>'
          + '<td style="text-align:right">' + fmt(p.rankNo) + '</td>'
          + '<td style="text-align:right">' + fmt(p.itemCount) + '</td>'
          + '<td>' + statusPill(p.status) + '</td>'
          + '<td>' + String(p.updateTime || '').replace('T', ' ').slice(0, 19) + '</td>'
          + '<td style="text-align:center;white-space:nowrap">' + planRowBtns(p) + '</td>'
          + '</tr>';
      }).join('') : '<tr><td colspan="9"><div class="empty">还没有方案。先保存档案，再点“按档案生成冲稳保方案”。</div></td></tr>';
      return true;
    }).catch(function (e) { $('planHint').textContent = '加载方案失败：' + e.message; });
  }

  function copyItems(items) {
    return (items || []).map(function (it) {
      return {
        tier: it.tier, schoolId: it.schoolId, majorId: it.majorId,
        refMinScore: it.refMinScore, refMinRank: it.refMinRank, probability: it.probability,
        schoolName: it.schoolName, majorName: it.majorName, city: it.city
      };
    });
  }

  function openPlan(id) {
    return planApi('GET', '/api/plans/' + id).then(function (body) {
      planState.current = body.data;
      planState.editItems = copyItems(body.data.items);
      $('planPrecheckBox').style.display = 'none';
      $('planReviewBox').style.display = 'none';
      renderDetail();
      return true;
    }).catch(function (e) { $('planHint').textContent = '打开方案失败：' + e.message; });
  }

  function renderDetail() {
    var p = planState.current;
    if (!p) { $('planDetailPanel').style.display = 'none'; return; }
    var editable = Number(p.status) === 1;
    $('planDetailPanel').style.display = '';
    $('detailTitle').textContent = p.planNo + ' · ' + p.title + ' · ' + (PLAN_STATUS[p.status] || '') + ' · v' + p.version;
    $('detailBody').innerHTML = planState.editItems.map(function (it, i) {
      var acts = editable
        ? '<button class="btn btn-ghost btn-xs" data-item-up="' + i + '"' + (i === 0 ? ' disabled' : '') + '>上移</button>'
          + '<button class="btn btn-ghost btn-xs" data-item-down="' + i + '"' + (i === planState.editItems.length - 1 ? ' disabled' : '') + '>下移</button>'
          + '<button class="btn btn-ghost btn-xs" data-item-del="' + i + '">删除</button>'
        : '<span class="hint">只读</span>';
      return '<tr>'
        + '<td>' + (i + 1) + '</td>'
        + '<td>' + (TIER_LABEL[it.tier] || it.tier) + '</td>'
        + '<td>' + esc(it.schoolName || ('院校#' + it.schoolId)) + '</td>'
        + '<td>' + esc(it.majorName || ('专业#' + it.majorId)) + '</td>'
        + '<td style="text-align:right">' + fmt(it.refMinScore) + '</td>'
        + '<td style="text-align:right">' + fmt(it.refMinRank) + '</td>'
        + '<td style="text-align:right">' + (it.probability == null ? '—' : one(it.probability) + '%') + '</td>'
        + '<td style="text-align:center;white-space:nowrap">' + acts + '</td>'
        + '</tr>';
    }).join('');
    $('btnSaveItems').disabled = !editable;
    $('btnSubmitPlan').disabled = !editable;
    $('btnClonePlan').disabled = false;
    $('detailHint').textContent = editable
      ? '草稿可调整顺序或删除条目；点“保存修改”时带 version 做乐观锁校验，过期会返回 409。'
      : '方案已提交，只能查看或另存副本继续编辑。';
  }

  function saveItems() {
    var p = planState.current;
    if (!p) return;
    var payload = planState.editItems.map(function (it) {
      return { tier: it.tier, schoolId: it.schoolId, majorId: it.majorId,
        refMinScore: it.refMinScore, refMinRank: it.refMinRank, probability: it.probability };
    });
    planApi('PUT', '/api/plans/' + p.id, { version: p.version, items: payload }).then(function (b) {
      planState.current = b.data;
      planState.editItems = copyItems(b.data.items);
      renderDetail();
      $('detailHint').textContent = '已保存：' + b.data.itemCount + ' 条，version 升到 ' + b.data.version;
      loadPlans();
    }).catch(function (e) {
      $('detailHint').textContent = '保存失败：' + e.message + '（若提示已被修改，请收起后重新打开方案）';
    });
  }

  function renderPrecheck(d) {
    var box = $('planPrecheckBox');
    if (!box) return;
    box.style.display = '';
    var t = d.tiers || {};
    var risks = d.risks || [];
    $('planPrecheckMeta').textContent = '规则体检 · ' + (d.requiresConfirm ? '有风险，需二次确认' : '结构正常');
    var html = '<p><b>结构统计</b>：冲 ' + (t.CHONG || 0) + ' / 稳 ' + (t.WEN || 0) + ' / 保 ' + (t.BAO || 0)
      + '，共 ' + (d.itemCount || 0) + ' 条，平均估算概率 '
      + (d.avgProbability == null ? '—' : Number(d.avgProbability).toFixed(1) + '%') + '</p>';
    if (risks.length) {
      html += '<p><b>风险提示</b>：' + risks.map(esc).join('；') + '</p>';
    } else {
      html += '<p><b>体检结论</b>：' + esc(d.summary || '未发现明显结构风险') + '</p>';
    }
    html += '<p class="hint">该体检由规则引擎完成，不依赖大模型；点击“AI 讲评”可看模型组织后的完整建议。</p>';
    $('planPrecheckBody').innerHTML = html;
  }

  function precheckPlan(p) {
    return planApi('POST', '/api/plans/' + p.id + '/precheck', {}).then(function (b) {
      return b.data || null;
    });
  }

  function confirmAndSubmitPlan(p, showBox, onSuccess) {
    if (!p) return;
    precheckPlan(p).catch(function () { return null; }).then(function (d) {
      if (showBox) {
        if (d) renderPrecheck(d);
        else $('planPrecheckBox').style.display = 'none';
      }
      var msg;
      if (d) {
        var t = d.tiers || {};
        var risks = d.risks || [];
        msg = '提交前 AI 体检：' + p.planNo + '\n共 ' + (d.itemCount || 0) + ' 条，冲 ' + (t.CHONG || 0)
          + ' / 稳 ' + (t.WEN || 0) + ' / 保 ' + (t.BAO || 0);
        if (d.avgProbability != null) msg += '，平均估算概率 ' + Number(d.avgProbability).toFixed(1) + '%';
        msg += '。\n';
        if (risks.length) msg += '风险提示：\n- ' + risks.join('\n- ') + '\n';
        else msg += '结构：' + (d.summary || '未发现明显结构风险') + '\n';
        msg += '\n提交后方案不能再修改，确认提交？';
      } else {
        msg = '提交前体检接口不可用，是否仍要提交 ' + p.planNo + '？提交后方案不能再修改。';
      }
      if (!window.confirm(msg)) return;
      return planApi('POST', '/api/plans/' + p.id + '/submit', { version: p.version }).then(function (b) {
        if (showBox) $('planPrecheckBox').style.display = 'none';
        if (onSuccess) onSuccess(b);
      }).catch(function (e) {
        if (showBox) $('detailHint').textContent = '提交失败：' + e.message;
        else $('planHint').textContent = '提交失败：' + e.message;
      });
    });
  }

  function submitCurrent() {
    var p = planState.current;
    if (!p) return;
    confirmAndSubmitPlan(p, true, function (b) {
      planState.current = b.data;
      planState.editItems = copyItems(b.data.items);
      renderDetail();
      $('detailHint').textContent = '已提交，状态变为已提交，version=' + b.data.version;
      loadPlans();
    });
  }

  function cloneById(id) {
    planApi('POST', '/api/plans/' + id + '/clone').then(function (b) {
      var d = b.data;
      $('planHint').textContent = '已克隆为 ' + d.planNo + '（草稿）';
      return loadPlans().then(function () { return openPlan(d.id); });
    }).catch(function (e) { $('planHint').textContent = '克隆失败：' + e.message; });
  }

  function deleteById(id) {
    if (!window.confirm('删除草稿方案？明细会随主表级联删除。')) return;
    planApi('DELETE', '/api/plans/' + id).then(function () {
      if (planState.current && planState.current.id === Number(id)) {
        planState.current = null; $('planDetailPanel').style.display = 'none';
      }
      $('planHint').textContent = '已删除草稿方案 #' + id;
      loadPlans();
    }).catch(function (e) { $('planHint').textContent = '删除失败：' + e.message; });
  }

  function loadStaffAndAdmin() {
    var u = planState.user || {};
    if (u.role === 'TEACHER' || u.role === 'ADMIN') {
      $('staffPanel').style.display = '';
      $('staffDetail').style.display = 'none';
      planApi('GET', '/api/teacher/plans').then(function (b) {
        var list = b.data || [];
        $('staffCount').textContent = list.length + ' 份';
        $('staffBody').innerHTML = list.length ? list.map(function (p) {
          return '<tr>'
            + '<td>' + esc(p.planNo) + '</td>'
            + '<td>' + esc(p.studentName || p.username) + '<span class="hint"> @' + esc(p.username) + '</span></td>'
            + '<td>' + esc(p.title) + '</td>'
            + '<td>' + esc(p.provinceName) + ' · ' + p.examYear + ' · ' + esc(p.subjectName) + '</td>'
            + '<td style="text-align:right">' + fmt(p.score) + '</td>'
            + '<td style="text-align:right">' + fmt(p.rankNo) + '</td>'
            + '<td style="text-align:right">' + fmt(p.itemCount) + '</td>'
            + '<td>' + statusPill(p.status) + '</td>'
            + '<td style="text-align:center"><button class="btn btn-ghost btn-xs" data-staff-view="' + p.id + '">查看</button></td>'
            + '</tr>';
        }).join('') : '<tr><td colspan="9"><div class="empty">暂无学生方案。</div></td></tr>';
      }).catch(function (e) { $('staffCount').textContent = '加载失败：' + e.message; });
    }
    if (u.role === 'ADMIN') {
      $('adminPanel').style.display = '';
      planApi('GET', '/api/admin/overview').then(function (b) {
        var o = b.data || {};
        renderKpis('adminKpis', [
          { label: '账号数', value: fmt(o.users), sub: 'sys_user' },
          { label: '考生档案', value: fmt(o.profiles), sub: 'user_profile' },
          { label: '方案总数', value: fmt(o.plans), sub: '草稿 ' + fmt(o.drafts) + ' / 已提交 ' + fmt(o.submitted), cls: 'accent' },
          { label: '志愿明细', value: fmt(o.items), sub: 'volunteer_item' },
          { label: '审计日志', value: fmt(o.auditLogs), sub: '触发器写入', cls: 'teal' },
          { label: '推荐日志', value: fmt(o.recommendLogs), sub: 'log_recommend' }
        ]);
      }).catch(function () {});
      planApi('GET', '/api/admin/logs?type=audit&limit=20').then(function (b) {
        var rows = (b.data || {}).audit || [];
        $('auditBody').innerHTML = rows.map(function (r) {
          return '<tr><td>' + esc(r.tableName) + '</td><td>' + esc(r.actionType) + '</td><td>' + esc(r.recordId) + '</td>'
            + '<td title="' + esc(r.newValue) + '">' + esc(String(r.newValue || '').slice(0, 26)) + '</td>'
            + '<td>' + esc(r.operator) + '</td><td>' + String(r.createTime || '').replace('T', ' ').slice(5, 19) + '</td></tr>';
        }).join('') || '<tr><td colspan="6"><div class="empty">暂无日志</div></td></tr>';
      }).catch(function () {});
      planApi('GET', '/api/admin/logs?type=recommend&limit=20').then(function (b) {
        var rows = (b.data || {}).recommend || [];
        $('recoLogBody').innerHTML = rows.map(function (r) {
          return '<tr><td>' + esc(r.username || '游客') + '</td><td>' + esc(r.provinceName || r.provinceId) + '</td><td>' + esc(r.subjectName || r.subjectId) + '</td>'
            + '<td style="text-align:right">' + (r.score == null ? '—' : fmt(r.score)) + '</td>'
            + '<td style="text-align:right">' + (r.rankNo == null ? '—' : fmt(r.rankNo)) + '</td>'
            + '<td style="text-align:right">' + fmt(r.resultCount) + '</td>'
            + '<td style="text-align:right">' + fmt(r.costMs) + '</td>'
            + '<td>' + String(r.createTime || '').replace('T', ' ').slice(5, 19) + '</td></tr>';
        }).join('') || '<tr><td colspan="8"><div class="empty">暂无推荐日志</div></td></tr>';
      }).catch(function () {});
    }
  }

  function viewStaffPlan(id) {
    planApi('GET', '/api/teacher/plans/' + id).then(function (b) {
      var p = b.data;
      var rows = (p.items || []).map(function (it) {
        return '<tr><td>' + it.seqNo + '</td><td>' + (TIER_LABEL[it.tier] || it.tier) + '</td><td>' + esc(it.schoolName) + '</td>'
          + '<td>' + esc(it.majorName) + '</td><td style="text-align:right">' + fmt(it.refMinScore) + '</td>'
          + '<td style="text-align:right">' + fmt(it.refMinRank) + '</td><td style="text-align:right">' + (it.probability == null ? '—' : one(it.probability) + '%') + '</td></tr>';
      }).join('');
      $('staffDetail').innerHTML = '<h4 style="margin:2px 0 8px">' + esc(p.planNo) + ' · ' + esc(p.studentName || p.username)
        + ' · ' + esc(p.title) + ' · ' + (PLAN_STATUS[p.status] || '') + '</h4>'
        + '<div class="tbl-wrap"><table class="tbl small"><thead><tr><th>序号</th><th>梯度</th><th>院校</th><th>专业</th><th style="text-align:right">参考分</th><th style="text-align:right">参考位次</th><th style="text-align:right">概率</th></tr></thead><tbody>'
        + rows + '</tbody></table></div>';
      $('staffDetail').style.display = '';
    }).catch(function (e) { $('staffDetail').textContent = '查看失败：' + e.message; $('staffDetail').style.display = ''; });
  }

  function loadPlansTab() {
    if (planState.user) {
      renderBrandUser();
      if (!planState.loaded) enterPlanApp();
      return; // 已登录，保留当前界面状态
    }
    if (planToken()) {
      planApi('GET', '/api/auth/me').then(function (b) {
        planState.user = b.data;
        enterPlanApp();
      }).catch(function () {
        localStorage.removeItem('gk_token');
        planState.user = null;
        renderBrandUser(null);
        showLoggedOut();
      });
    } else {
      renderBrandUser(null);
      showLoggedOut();
    }
  }

  function bindPlans() {
    $('btnLogin').addEventListener('click', doLogin);
    $('btnRegister').addEventListener('click', doRegister);
    $('btnSaveProfile').addEventListener('click', saveProfile);
    $('btnGenPlan').addEventListener('click', genPlan);
    $('btnRefreshPlans').addEventListener('click', function () { loadPlans(); });
    $('btnCloseDetail').addEventListener('click', function () {
      planState.current = null; $('planDetailPanel').style.display = 'none';
      $('planPrecheckBox').style.display = 'none';
      $('planReviewBox').style.display = 'none';
    });
    $('btnAiReview').addEventListener('click', aiReview);
    $('btnSaveItems').addEventListener('click', saveItems);
    $('btnSubmitPlan').addEventListener('click', submitCurrent);
    $('btnClonePlan').addEventListener('click', function () {
      if (planState.current) cloneById(planState.current.id);
    });

    $('pfProvince').addEventListener('change', function () {
      var pv = Number(this.value);
      loadPfYears(pv).then(function () { previewRank(); });
    });
    $('pfYear').addEventListener('change', previewRank);
    $('pfSubject').addEventListener('change', previewRank);
    $('pfScore').addEventListener('change', previewRank);

    $('planBody').addEventListener('click', function (e) {
      var b = e.target.closest('button'); if (!b) return;
      var id = b.getAttribute('data-plan-open') || b.getAttribute('data-plan-submit') || b.getAttribute('data-plan-clone') || b.getAttribute('data-plan-del');
      if (!id) return;
      if (b.hasAttribute('data-plan-open')) openPlan(id);
      else if (b.hasAttribute('data-plan-submit')) {
        var p = planState.plans.find(function (x) { return String(x.id) === String(id); });
        if (!p) { $('planHint').textContent = '找不到该方案，请刷新后重试'; return; }
        confirmAndSubmitPlan(p, false, function () {
          loadPlans();
          $('planHint').textContent = '方案 #' + id + ' 已提交';
        });
      } else if (b.hasAttribute('data-plan-clone')) cloneById(id);
      else if (b.hasAttribute('data-plan-del')) deleteById(id);
    });

    $('detailBody').addEventListener('click', function (e) {
      var b = e.target.closest('button'); if (!b) return;
      var arr = planState.editItems;
      var idx = Number(b.getAttribute('data-item-up') || b.getAttribute('data-item-down') || b.getAttribute('data-item-del'));
      if (isNaN(idx)) return;
      if (b.hasAttribute('data-item-up') && idx > 0) {
        var t = arr[idx - 1]; arr[idx - 1] = arr[idx]; arr[idx] = t;
      } else if (b.hasAttribute('data-item-down') && idx < arr.length - 1) {
        var t2 = arr[idx + 1]; arr[idx + 1] = arr[idx]; arr[idx] = t2;
      } else if (b.hasAttribute('data-item-del')) {
        if (arr.length <= 1) { $('detailHint').textContent = '至少要保留 1 条志愿'; return; }
        arr.splice(idx, 1);
      }
      renderDetail();
      $('detailHint').textContent = '顺序已调整（尚未保存），点“保存修改”才会写库。';
    });

    $('staffBody').addEventListener('click', function (e) {
      var b = e.target.closest('button[data-staff-view]'); if (!b) return;
      viewStaffPlan(b.getAttribute('data-staff-view'));
    });
  }


  /* ---------------- 启动 ---------------- */
  function boot() {
    bind();
    api('lib/china.json').then(function (geo) {
      echarts.registerMap('china', geo);
    }).catch(function () {
      // 地图数据缺失时不影响其他页面
    }).then(function () {
      return loadMeta();
    }).then(function () {
      loadBadges();
      renderBrandUser(null);
      loadPlansTab();
      loadAiStatus();
      switchTab(state.tab);
    }).catch(function (e) {
      $('mapHint').textContent = '初始化失败：' + e.message;
    });
  }

  document.addEventListener('DOMContentLoaded', boot);
})();

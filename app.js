/* ==========================================================================
   차세아낀표 — 2027 자동차세 연납 할인 & 자동차 할부 이자 계산기
   순수 브라우저 계산 · 외부 요청 없음 · 입력값은 URL 쿼리로만 공유
   ========================================================================== */
(function () {
  'use strict';

  var CFG = window.CAR_TAX_CONFIG || {};

  /* 기준: 2027-01-01 시행 지방세법 (2026-12-25 확인)
     · 지방세법 제127조(과세표준과 세율) · 제128조(납기와 징수방법, 연납)
     · 지방세법 제151조(지방교육세) · 시행령 제125조 제6항(연납 공제 이자율 5%) */
  var POLICY = {
    asOf: '2027-01-01',
    verified: '2026-12-25',
    ccBands: [
      { max: 1000, rate: 80, label: '1,000cc 이하' },
      { max: 1600, rate: 140, label: '1,600cc 이하' },
      { max: Infinity, rate: 200, label: '1,600cc 초과' }
    ],
    evFlat: 100000,       /* 배기량 없는 승용차(전기·수소 등) 정액 */
    eduRate: 0.30,        /* 지방교육세 = 자동차세의 30% */
    reductionStartAge: 3, /* 3년차부터 */
    reductionStepPct: 5,  /* 연 5% */
    reductionMaxPct: 50,  /* 최대 50% (12년차 이상) */
    maxAge: 12,
    interestRate: 0.05,   /* 연납 공제 이자율 연 5% (시행령 제125조 제6항) */
    daysInYear: 365,      /* 2027년 평년 */
    prepay: [
      { key: 'jan', name: '1월 연납', window: '1월 16~31일', days: 334 },
      { key: 'mar', name: '3월 연납', window: '3월 16~31일', days: 275 },
      { key: 'jun', name: '6월 연납', window: '6월 16~30일', days: 184 },
      { key: 'sep', name: '9월 연납', window: '9월 16~30일', days: 92 }
    ],
    loanMinMonths: 12,
    loanMaxMonths: 72
  };

  /* ---------- 숫자·표시 도우미 ---------- */
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function esc(s) {
    return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }
  function num(v, fallback) {
    var n = parseFloat(String(v).replace(/,/g, ''));
    return isFinite(n) ? n : (fallback || 0);
  }
  function clampNum(v, min, max, fallback) {
    var n = num(v, fallback);
    if (n < min) n = min;
    if (n > max) n = max;
    return n;
  }
  function floor10(x) { return Math.floor(x / 10) * 10; }
  function fmtWon(n) { return Math.round(n).toLocaleString('ko-KR') + '원'; }
  function fmtPct(n, digits) {
    var d = digits === undefined ? 2 : digits;
    return (Math.round(n * Math.pow(10, d)) / Math.pow(10, d)).toFixed(d).replace(/\.?0+$/, '') + '%';
  }

  /* ============================================================
     자동차세 계산
     ============================================================ */
  function ccBand(cc) {
    for (var i = 0; i < POLICY.ccBands.length; i++) {
      if (cc <= POLICY.ccBands[i].max) return POLICY.ccBands[i];
    }
    return POLICY.ccBands[POLICY.ccBands.length - 1];
  }

  function calcCarTax(input) {
    var taxYear = Math.round(clampNum(input.taxYear, 2000, 2100, 2027));
    var regYear = Math.round(clampNum(input.regYear, 1980, taxYear, 2021));
    var carType = input.carType === 'ev' ? 'ev' : 'ice';
    var age = taxYear - regYear + 1; /* 등록 연도를 1년차로 셈 */

    if (carType === 'ev') {
      var evBase = POLICY.evFlat;
      var evEdu = floor10(evBase * POLICY.eduRate);
      return {
        carType: 'ev', age: null, reductionPct: 0, ccRate: 0, ccBand: '정액 (배기량 없음)',
        baseBefore: evBase, base: evBase, edu: evEdu, total: evBase + evEdu
      };
    }

    var cc = Math.max(0, Math.round(num(input.cc, 0)));
    var band = ccBand(cc);
    var baseBefore = cc * band.rate;
    var reductionPct = 0;
    if (age >= POLICY.reductionStartAge) {
      var nEff = Math.min(age, POLICY.maxAge);
      reductionPct = POLICY.reductionStepPct * (nEff - 2);
      if (reductionPct > POLICY.reductionMaxPct) reductionPct = POLICY.reductionMaxPct;
    }
    var base = floor10(baseBefore * (1 - reductionPct / 100));
    var edu = floor10(base * POLICY.eduRate);
    return {
      carType: 'ice', age: age, reductionPct: reductionPct, ccRate: band.rate, ccBand: band.label,
      baseBefore: baseBefore, base: base, edu: edu, total: base + edu
    };
  }

  /* 연납 시기별 공제: 공제액 = 남은 기간 일수/365 × 연 5% × 연세액 (10원 미만 절사) */
  function prepaySchedule(total) {
    var rows = POLICY.prepay.map(function (p) {
      var ratePct = p.days / POLICY.daysInYear * POLICY.interestRate * 100;
      var saving = floor10(total * (ratePct / 100));
      var limited = total > 0 && total < 100000 && (p.key === 'jun' || p.key === 'sep');
      return {
        key: p.key, name: p.name, window: p.window, days: p.days,
        ratePct: ratePct, saving: saving, pay: total - saving, limited: limited
      };
    });
    return rows;
  }

  /* ============================================================
     자동차 할부 (원리금균등)
     ============================================================ */
  function calcLoan(price, down, annualRate, months) {
    var p = Math.max(0, num(price, 0));
    var d = Math.max(0, num(down, 0));
    var rate = clampNum(annualRate, 0, 100, 0);
    var rawMonths = Math.round(num(months, 48));
    var n = Math.round(clampNum(rawMonths, POLICY.loanMinMonths, POLICY.loanMaxMonths, 48));
    var principal = Math.max(0, p - d);
    var r = rate / 100 / 12;
    var monthly = 0;
    if (principal > 0) {
      monthly = r === 0 ? principal / n : principal * r / (1 - Math.pow(1 + r, -n));
    }
    var totalPay = monthly * n;
    var interest = totalPay - principal;

    /* 회차 미리보기 (1회차 · 중간 · 마지막) */
    var bal = principal;
    var preview = {};
    var mid = Math.ceil(n / 2);
    for (var m = 1; m <= n; m++) {
      var intPart = bal * r;
      var prinPart = Math.min(bal, monthly - intPart);
      if (m === 1 || m === mid || m === n) {
        preview[m] = { interest: intPart, principal: prinPart, balance: Math.max(0, bal - prinPart) };
      }
      bal -= prinPart;
    }

    return {
      price: p, down: d, principal: principal, rate: rate, requestedMonths: rawMonths, months: n,
      monthly: monthly, totalPay: totalPay, interest: interest,
      downPct: p > 0 ? (d / p * 100) : 0,
      interestShare: totalPay > 0 ? (interest / totalPay * 100) : 0,
      preview: preview, midMonth: mid,
      downExceeds: d > p, monthsOutOfRange: rawMonths < POLICY.loanMinMonths || rawMonths > POLICY.loanMaxMonths
    };
  }

  /* ============================================================
     상태 · 렌더링
     ============================================================ */
  var state = { tab: 'tax' };

  function readTaxInputs() {
    return {
      carType: ($('#carType') || {}).value || 'ice',
      cc: ($('#displacement') || {}).value,
      regYear: ($('#regYear') || {}).value,
      taxYear: ($('#taxYear') || {}).value || 2027
    };
  }

  function renderTax() {
    var input = readTaxInputs();
    var res = calcCarTax(input);
    var ccField = $('#ccField');
    if (ccField) ccField.hidden = res.carType === 'ev';

    if ($('#annualTotal')) $('#annualTotal').textContent = fmtWon(res.total);
    if ($('#annualBase')) $('#annualBase').textContent = fmtWon(res.base);
    if ($('#eduTax')) $('#eduTax').textContent = fmtWon(res.edu);
    if ($('#baseBefore')) $('#baseBefore').textContent = fmtWon(res.baseBefore);
    if ($('#halfPay')) $('#halfPay').textContent = fmtWon(res.total / 2);

    if ($('#ageInfo')) {
      if (res.carType === 'ev') {
        $('#ageInfo').textContent = '전기·수소차 정액 · 차령 경감 없음';
      } else if (res.reductionPct > 0) {
        $('#ageInfo').textContent = '차령 ' + res.age + '년차 · 경감 ' + res.reductionPct + '%';
      } else {
        $('#ageInfo').textContent = '차령 ' + res.age + '년차 · 경감 없음 (3년차부터)';
      }
    }
    if ($('#ccRateInfo')) {
      $('#ccRateInfo').textContent = res.carType === 'ev'
        ? '정액 100,000원'
        : res.ccRate + '원 · ' + res.ccBand;
    }
    if ($('#taxNote')) {
      $('#taxNote').textContent = res.carType === 'ev'
        ? '10원 미만 절사 · 전기·수소차는 배기량과 무관하게 정액 10만원 + 지방교육세 3만원이에요.'
        : '10원 미만 절사 · 지방자치단체 조례·감면(장애인·다자녀·승요일제 등)에 따라 달라질 수 있어요.';
    }

    renderPrepay(res.total);
    syncQuery();
  }

  function renderPrepay(total) {
    var rows = prepaySchedule(total);
    var maxSaving = 0;
    rows.forEach(function (r) { if (!r.limited && r.saving > maxSaving) maxSaving = r.saving; });

    var host = $('#prepayBars');
    if (host) {
      host.innerHTML = rows.map(function (r) {
        var pct = maxSaving > 0 ? Math.max(3, Math.round(r.saving / maxSaving * 100)) : 0;
        var cls = 'prepay-row' + (r.key === 'jan' ? ' is-best' : '') + (r.limited ? ' is-limited' : '');
        var win = r.window + (r.key === 'jan' && total >= 100000 ? ' · 2027년 1월 31일(일) → 2월 1일(월) 연장' : '');
        var netLabel = r.key === 'jun' || r.key === 'sep' ? '납부액(2기분 연납)' : '납부액';
        return '<div class="' + cls + '" role="listitem" data-key="' + r.key + '">' +
          '<div class="prepay-meta"><span class="prepay-name">' + esc(r.name) + '</span><span class="prepay-win">' + esc(win) + '</span></div>' +
          '<div class="prepay-track" aria-hidden="true"><span class="prepay-fill" style="width:' + pct + '%"></span></div>' +
          '<div class="prepay-val">' +
            '<span class="prepay-saving">−' + esc(fmtWon(r.saving)) + '</span>' +
            '<span class="prepay-rate">연세액의 약 ' + esc(fmtPct(r.ratePct, 2)) + ' 공제</span>' +
            '<span class="prepay-net">' + esc(netLabel) + ' ' + esc(fmtWon(r.pay)) + '</span>' +
          '</div>' +
        '</div>';
      }).join('');
    }

    var best = rows[0];
    if ($('#bestOption')) {
      $('#bestOption').textContent = total > 0
        ? best.name + '이 가장 유리해요 — ' + fmtWon(best.saving) + ' 절약 (연세액 대비 ' + fmtPct(best.ratePct, 2) + ')'
        : '차량 정보를 입력하면 연납 절약액을 비교해 드려요';
    }
    if ($('#prepayNote')) {
      var warn = total > 0 && total < 100000;
      $('#prepayNote').classList.toggle('is-warn', warn);
      $('#prepayNote').textContent = warn
        ? '연세액이 10만원 미만이라 6월·9월 연납은 신청할 수 없고 1월·3월 연납만 가능해요. 6월·9월은 1·2기분 일괄부과 대상이에요.'
        : '6월·9월 연납은 하반기(제2기분) 세액만 대상이라 1기분(6월 정기분)은 따로 냅니다. 연세액 10만원 미만 차량은 1월·3월 연납만 가능해요.';
    }
  }

  function renderLoan() {
    var res = calcLoan(
      ($('#carPrice') || {}).value,
      ($('#downPayment') || {}).value,
      ($('#interestRate') || {}).value,
      ($('#loanMonths') || {}).value
    );
    var err = $('#loanError');
    if (err) {
      var msgs = [];
      if (res.downExceeds) msgs.push('선수금이 차량가보다 큽니다. 선수금을 차량가 이하로 입력하세요.');
      if (res.monthsOutOfRange) msgs.push('할부 개월은 12~72개월 사이로 입력하세요. (' + res.months + '개월로 계산)');
      err.hidden = msgs.length === 0;
      err.textContent = msgs.join(' ');
    }

    if ($('#monthlyPayment')) $('#monthlyPayment').textContent = fmtWon(res.monthly);
    if ($('#loanSub')) $('#loanSub').textContent = '할부 원금 ' + fmtWon(res.principal) + ' · ' + res.months + '개월 · 연 ' + res.rate + '%';
    if ($('#loanPrincipal')) $('#loanPrincipal').textContent = fmtWon(res.principal);
    if ($('#downPct')) $('#downPct').textContent = fmtPct(res.downPct, 1);
    if ($('#totalInterest')) $('#totalInterest').textContent = fmtWon(res.interest);
    if ($('#totalPayment')) $('#totalPayment').textContent = fmtWon(res.totalPay);
    if ($('#interestShare')) $('#interestShare').textContent = fmtPct(res.interestShare, 1);

    var p1 = res.preview[1] || { interest: 0, principal: 0 };
    var pm = res.preview[res.midMonth] || { interest: 0, principal: 0 };
    var pn = res.preview[res.months] || { interest: 0, principal: 0 };
    if ($('#firstRow')) $('#firstRow').textContent = '이자 ' + fmtWon(p1.interest) + ' · 원금 ' + fmtWon(p1.principal);
    if ($('#midRow')) $('#midRow').textContent = '이자 ' + fmtWon(pm.interest) + ' · 원금 ' + fmtWon(pm.principal);
    if ($('#lastRow')) $('#lastRow').textContent = '이자 ' + fmtWon(pn.interest) + ' · 원금 ' + fmtWon(pn.principal);

    syncQuery();
  }

  /* ============================================================
     탭 · 쿼리 · 복사
     ============================================================ */
  function setTab(tab) {
    state.tab = tab === 'loan' ? 'loan' : 'tax';
    var isTax = state.tab === 'tax';
    var tabTax = $('#tabTax'), tabLoan = $('#tabLoan');
    var panelTax = $('#panelTax'), panelLoan = $('#panelLoan');
    if (tabTax) {
      tabTax.classList.toggle('is-active', isTax);
      tabTax.setAttribute('aria-selected', isTax ? 'true' : 'false');
      tabTax.setAttribute('tabindex', isTax ? '0' : '-1');
    }
    if (tabLoan) {
      tabLoan.classList.toggle('is-active', !isTax);
      tabLoan.setAttribute('aria-selected', !isTax ? 'true' : 'false');
      tabLoan.setAttribute('tabindex', !isTax ? '0' : '-1');
    }
    if (panelTax) panelTax.hidden = !isTax;
    if (panelLoan) panelLoan.hidden = isTax;
    syncQuery();
  }

  function syncQuery() {
    if (!window.history || !window.history.replaceState) return;
    try {
      var p = new URLSearchParams();
      p.set('tab', state.tab);
      if (state.tab === 'tax') {
        p.set('type', ($('#carType') || {}).value || 'ice');
        p.set('cc', String(($('#displacement') || {}).value || ''));
        p.set('ry', String(($('#regYear') || {}).value || ''));
        p.set('ty', String(($('#taxYear') || {}).value || '2027'));
      } else {
        p.set('price', String(($('#carPrice') || {}).value || ''));
        p.set('down', String(($('#downPayment') || {}).value || ''));
        p.set('rate', String(($('#interestRate') || {}).value || ''));
        p.set('months', String(($('#loanMonths') || {}).value || ''));
      }
      var url = window.location.pathname + '?' + p.toString();
      window.history.replaceState(null, '', url);
    } catch (e) { /* ignore */ }
  }

  function readQuery() {
    try {
      var q = new URLSearchParams(window.location.search || '');
      if (q.get('tab') === 'loan') state.tab = 'loan';
      if (q.get('type') === 'ev' || q.get('type') === 'ice') { if ($('#carType')) $('#carType').value = q.get('type'); }
      if (q.get('cc')) { if ($('#displacement')) $('#displacement').value = q.get('cc'); }
      if (q.get('ry')) { if ($('#regYear')) $('#regYear').value = q.get('ry'); }
      if (q.get('ty')) { if ($('#taxYear')) $('#taxYear').value = q.get('ty'); }
      if (q.get('price')) { if ($('#carPrice')) $('#carPrice').value = q.get('price'); }
      if (q.get('down')) { if ($('#downPayment')) $('#downPayment').value = q.get('down'); }
      if (q.get('rate')) { if ($('#interestRate')) $('#interestRate').value = q.get('rate'); }
      if (q.get('months')) { if ($('#loanMonths')) $('#loanMonths').value = q.get('months'); }
    } catch (e) { /* ignore */ }
  }

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      try {
        var ta = document.createElement('textarea');
        ta.value = text;
        ta.setAttribute('readonly', '');
        ta.style.position = 'fixed';
        ta.style.left = '-9999px';
        document.body.appendChild(ta);
        ta.select();
        var ok = document.execCommand('copy');
        document.body.removeChild(ta);
        ok ? resolve() : reject(new Error('copy failed'));
      } catch (e) { reject(e); }
    });
  }

  function taxSummary() {
    var res = calcCarTax(readTaxInputs());
    var rows = prepaySchedule(res.total);
    var lines = [
      '[차세아낀표] 2027 자동차세 모의계산',
      res.carType === 'ev' ? '차종: 전기·수소차 (정액)' : ('차종: 배기량 ' + num(readTaxInputs().cc, 0) + 'cc · 차령 ' + res.age + '년차 · 경감 ' + res.reductionPct + '%'),
      '자동차세 본세 ' + fmtWon(res.base) + ' + 지방교육세 ' + fmtWon(res.edu) + ' = 연 ' + fmtWon(res.total),
      '연납 시기별 절약: ' + rows.map(function (r) { return r.name + ' ' + fmtWon(r.saving); }).join(' / '),
      '가장 유리: ' + rows[0].name + ' (' + fmtWon(rows[0].saving) + ' 절약)',
      '※ 참고용 모의계산 · 실제 금액은 위택스·지자체 고지서 확인'
    ];
    return lines.join('\n');
  }

  function loanSummary() {
    var res = calcLoan(
      ($('#carPrice') || {}).value, ($('#downPayment') || {}).value,
      ($('#interestRate') || {}).value, ($('#loanMonths') || {}).value
    );
    return [
      '[차세아낀표] 자동차 할부 모의계산 (원리금균등)',
      '차량가 ' + fmtWon(res.price) + ' − 선수금 ' + fmtWon(res.down) + ' = 할부 원금 ' + fmtWon(res.principal),
      '연 금리 ' + res.rate + '% · ' + res.months + '개월 → 월 납입액 ' + fmtWon(res.monthly),
      '총 이자 ' + fmtWon(res.interest) + ' · 총 납입액 ' + fmtWon(res.totalPay),
      '※ 참고용 모의계산 · 실제 조건은 금융사 견적서 확인'
    ].join('\n');
  }

  function showCopyStatus(el, ok) {
    if (!el) return;
    el.textContent = ok ? '복사했어요' : '직접 선택해 복사해 주세요';
    window.setTimeout(function () { if (el.textContent === '복사했어요' || el.textContent === '직접 선택해 복사해 주세요') el.textContent = ''; }, 2400);
  }

  /* ============================================================
     배너 슬롯 렌더 (AI 부수익 진단기 · 쿠팡 파트너스 중간/하단)
     ============================================================ */
  function renderSlots() {
    var kit = CFG.paidKit || {};
    var kitSlot = document.getElementById('paid-kit-slot');
    if (kitSlot) {
      if (kit.enabled && kit.url) {
        kitSlot.hidden = false;
        kitSlot.setAttribute('data-slot-state', 'active');
        kitSlot.innerHTML =
          '<aside class="promo-card promo-kit" id="paid-kit-card" aria-label="' + esc(kit.title || '연결 배너') + '">' +
            '<div class="promo-body">' +
              '<span class="promo-badge">' + esc(kit.badge || '추천') + '</span>' +
              '<h3 class="promo-title">' + esc(kit.title || '') + '</h3>' +
              '<p class="promo-desc">' + esc(kit.description || '') + '</p>' +
              (kit.note ? '<p class="promo-note">' + esc(kit.note) + '</p>' : '') +
            '</div>' +
            '<div class="promo-action">' +
              '<a class="btn btn-primary" id="paid-kit-cta" href="' + esc(kit.url) + '" target="_blank" rel="' + esc(kit.rel || 'noopener') + '">' + esc(kit.ctaLabel || '보러 가기') + '</a>' +
            '</div>' +
          '</aside>';
      } else {
        kitSlot.hidden = true; kitSlot.setAttribute('data-slot-state', 'off'); kitSlot.innerHTML = '';
      }
    }

    var cp = CFG.coupangBanner || {};
    var cpSlot = document.getElementById('coupang-banner-slot');
    if (cpSlot) {
      if (cp.enabled && cp.url) {
        cpSlot.hidden = false; cpSlot.setAttribute('data-slot-state', 'active');
        cpSlot.innerHTML =
          '<aside class="promo-card promo-coupang" id="coupang-banner" aria-label="' + esc(cp.title || '쿠팡 파트너스 배너') + '">' +
            (cp.imageUrl ? '<img class="promo-image" src="' + esc(cp.imageUrl) + '" alt="" loading="lazy">' : '') +
            '<div class="promo-body">' +
              '<span class="promo-badge promo-badge-coupang">' + esc(cp.badge || '쿠팡 파트너스') + '</span>' +
              '<h3 class="promo-title">' + esc(cp.title || '') + '</h3>' +
              '<p class="promo-desc">' + esc(cp.description || '') + '</p>' +
              '<p class="promo-disclosure" id="coupang-disclosure">' + esc(cp.disclosure || '') + '</p>' +
            '</div>' +
            '<div class="promo-action"><a class="btn btn-primary" id="coupang-cta" href="' + esc(cp.url) + '" target="_blank" rel="noopener sponsored">' + esc(cp.ctaLabel || '보러 가기') + '</a></div>' +
          '</aside>';
      } else {
        cpSlot.hidden = true; cpSlot.setAttribute('data-slot-state', 'off'); cpSlot.innerHTML = '';
      }
    }

    var cm = CFG.coupangMidBanner || {};
    var cmSlot = document.getElementById('coupang-mid-slot');
    if (cmSlot) {
      if (cm.enabled && cm.url) {
        cmSlot.hidden = false; cmSlot.setAttribute('data-slot-state', 'active');
        cmSlot.innerHTML =
          '<a class="tip-pick" id="coupang-mid-card" href="' + esc(cm.url) + '" target="_blank" rel="noopener sponsored">' +
            (cm.kicker ? '<span class="tip-pick-kicker">' + esc(cm.kicker) + '</span>' : '') +
            '<span class="tip-pick-title">' + esc(cm.title || '') + '</span>' +
            '<span class="tip-pick-desc">' + esc(cm.description || '') + '</span>' +
            '<span class="tip-pick-more" id="coupang-mid-cta">' + esc(cm.ctaLabel || '자세히 보기') + ' <span aria-hidden="true">→</span></span>' +
            '<span class="tip-pick-foot"><span class="tip-pick-partner">쿠팡 파트너스</span><span id="coupang-mid-disclosure">' + esc(cm.disclosure || '') + '</span></span>' +
          '</a>';
      } else {
        cmSlot.hidden = true; cmSlot.setAttribute('data-slot-state', 'off'); cmSlot.innerHTML = '';
      }
    }
  }

  /* ============================================================
     초기화
     ============================================================ */
  function init() {
    if (!$('#taxForm') || !$('#loanForm')) return;

    renderSlots();
    readQuery();

    var tabTax = $('#tabTax'), tabLoan = $('#tabLoan');
    if (tabTax) tabTax.addEventListener('click', function () { setTab('tax'); });
    if (tabLoan) tabLoan.addEventListener('click', function () { setTab('loan'); });
    [tabTax, tabLoan].forEach(function (btn) {
      if (!btn) return;
      btn.addEventListener('keydown', function (e) {
        if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
          e.preventDefault();
          setTab(state.tab === 'tax' ? 'loan' : 'tax');
          var next = state.tab === 'tax' ? tabTax : tabLoan;
          if (next) next.focus();
        }
      });
    });

    var taxForm = $('#taxForm');
    taxForm.addEventListener('input', renderTax);
    taxForm.addEventListener('change', renderTax);
    var loanForm = $('#loanForm');
    loanForm.addEventListener('input', renderLoan);
    loanForm.addEventListener('change', renderLoan);

    var copyTaxBtn = $('#copyTaxBtn');
    if (copyTaxBtn) {
      copyTaxBtn.addEventListener('click', function () {
        copyText(taxSummary()).then(function () { showCopyStatus($('#copyTaxStatus'), true); })
          .catch(function () { showCopyStatus($('#copyTaxStatus'), false); });
      });
    }
    var copyLoanBtn = $('#copyLoanBtn');
    if (copyLoanBtn) {
      copyLoanBtn.addEventListener('click', function () {
        copyText(loanSummary()).then(function () { showCopyStatus($('#copyLoanStatus'), true); })
          .catch(function () { showCopyStatus($('#copyLoanStatus'), false); });
      });
    }

    setTab(state.tab);
    renderTax();
    renderLoan();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  /* 테스트·디버그용 공개 API (외부 요청 없음) */
  window.CarTaxApp = {
    POLICY: POLICY,
    calcCarTax: calcCarTax,
    prepaySchedule: prepaySchedule,
    calcLoan: calcLoan,
    setTab: setTab
  };
})();

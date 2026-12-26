#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
차세아낀표 — 2027 자동차세 연납 할인 & 자동차 할부 이자 계산기 로컬 Playwright 전수 검증

실행 (프로젝트 루트 기준):
    python3 tests/verify.py
"""
import json
import math
import os
import re
import socket
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PREVIEWS = os.path.join(ROOT, "previews")
REPORT_PATH = os.path.join(HERE, "report.json")
TODAY = "2026-12-25"
DEPLOY_URL = "https://koreansumilim.github.io/car-tax-installment-calc/"
AI_FINDER_URL = "https://koreansumilim.github.io/ai-income-finder/"
OFFICIAL_DISCLOSURE = "이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다."
MID_URL = "https://link.coupang.com/a/jKV0moSAay?subid=webtool"
BOTTOM_URL = "https://link.coupang.com/a/jKV3g23IUS?subid=webtool"
MOCK_MID_URL = "https://link.coupang.com/a/MOCKCART1"
MOCK_BOTTOM_URL = "https://link.coupang.com/a/MOCKCART2"
SHARED_A2HS = "/workspace/projects/shared/a2hs.js"

BUNDLED_LIBS = "/workspace/.local/chromium-deps/root/usr/lib/x86_64-linux-gnu"
if os.path.isdir(BUNDLED_LIBS):
    cur = os.environ.get("LD_LIBRARY_PATH", "")
    if BUNDLED_LIBS not in cur:
        os.environ["LD_LIBRARY_PATH"] = BUNDLED_LIBS + (":" + cur if cur else "")

from playwright.sync_api import sync_playwright  # noqa: E402

results = []
metrics = {}


def check(cid, name, cond, detail=""):
    ok = bool(cond)
    results.append({"id": cid, "name": name, "ok": ok, "detail": str(detail)[:500]})
    print(f"[{'PASS' if ok else 'FAIL'}] {cid} — {name}" + (f" :: {detail}" if detail else ""))
    return ok


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close(); return port


def start_server():
    port = free_port()
    proc = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"], cwd=ROOT,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.time() + 10
    while time.time() < end:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return proc, f"http://127.0.0.1:{port}"
        time.sleep(0.1)
    raise RuntimeError("server did not start")


class ConsoleTracker:
    def __init__(self, base_origin):
        self.base_origin = base_origin
        self.console_errors = []; self.page_errors = []; self.external_requests = []; self.failed_requests = []

    def attach(self, page, label=""):
        def on_console(msg):
            if msg.type == "error":
                self.console_errors.append(f"{label}: {msg.text}")

        def on_pageerror(err):
            self.page_errors.append(f"{label}: {err}")

        def on_request(req):
            url = req.url
            if url.startswith("data:") or url.startswith("blob:"):
                return
            if not url.startswith(self.base_origin):
                (self.external_requests.append(f"{label}: {url}") if ("goatcounter" not in url and "gc.zgo.at" not in url) else None)

        def on_failed(req):
            if not req.url.startswith("data:"):
                self.failed_requests.append(f"{label}: {req.url}")

        page.on("console", on_console); page.on("pageerror", on_pageerror)
        page.on("request", on_request); page.on("requestfailed", on_failed)


def overflow_info(page):
    return page.evaluate("""() => {
        const de = document.documentElement; const win = window.innerWidth; const offenders = [];
        document.querySelectorAll('body *').forEach(el => {
            if (el.closest('.skip-link')) return;
            const cs = getComputedStyle(el);
            if (cs.display === 'none' || cs.visibility === 'hidden') return;
            let anc = el.parentElement, inScroll = false;
            while (anc && anc !== document.body) {
                const acs = getComputedStyle(anc);
                if (/(auto|scroll|hidden)/.test(acs.overflowX)) { inScroll = true; break; }
                anc = anc.parentElement;
            }
            if (inScroll) return;
            const r = el.getBoundingClientRect();
            if (r.width > 0 && (r.right > win + 1 || r.left < -1)) {
                offenders.push({tag: el.tagName, cls: el.className && String(el.className).slice(0, 60), left: Math.round(r.left), right: Math.round(r.right)});
            }
        });
        return {docScrollWidth: de.scrollWidth, innerWidth: win, offenders: offenders.slice(0, 8)};
    }""")


def no_overflow(page, label):
    o = overflow_info(page)
    check("mobile.overflow." + label, f"가로 스크롤 없음 ({label})",
          o["docScrollWidth"] <= o["innerWidth"] + 1 and not o["offenders"], o)


# ---------------- Independent Python reference model ----------------
def floor10(x):
    return math.floor((x + 1e-6) / 10) * 10


def ref_car_tax(car_type, cc, reg_year, tax_year):
    age = tax_year - reg_year + 1
    if car_type == "ev":
        base = 100000
        edu = floor10(base * 0.3)
        return {"age": None, "red": 0, "base_before": base, "base": base, "edu": edu, "total": base + edu}
    rate = 80 if cc <= 1000 else (140 if cc <= 1600 else 200)
    base_before = cc * rate
    red = 0
    if age >= 3:
        n = min(age, 12)
        red = 5 * (n - 2)
    base = floor10(base_before * (1 - red / 100.0))
    edu = floor10(base * 0.3)
    return {"age": age, "red": red, "base_before": base_before, "base": base, "edu": edu, "total": base + edu}


def ref_prepay(total):
    out = {}
    for k, days in [("jan", 334), ("mar", 275), ("jun", 184), ("sep", 92)]:
        out[k] = floor10(total * (days / 365.0) * 0.05)
    return out


def ref_loan(price, down, annual, n):
    P = max(0.0, price - down)
    r = annual / 100.0 / 12.0
    if P == 0:
        M = 0.0
    elif r == 0:
        M = P / n
    else:
        M = P * r / (1 - (1 + r) ** -n)
    return {"principal": P, "monthly": M, "total": M * n, "interest": M * n - P}


MOCK_CONFIG_JS = """
(() => {
  const MOCK = {
    paidKit: { enabled: true, url: '%s' },
    coupangMidBanner: { enabled: true, url: '%s',
      kicker: '💡 테스트 중간 팁', title: '테스트 중간 카드', description: '중간 카드 설명',
      ctaLabel: '살펴보기', disclosure: '%s' },
    coupangBanner: { enabled: true, url: '%s', badge: '쿠팡 파트너스',
      title: '테스트 하단 배너', description: '하단 배너 설명', imageUrl: '', ctaLabel: '쿠팡에서 보기',
      disclosure: '%s' }
  };
  let real;
  Object.defineProperty(window, 'CAR_TAX_CONFIG', {
    configurable: true,
    set(v) { real = v; Object.assign(v, MOCK); },
    get() { return real; }
  });
})();
""" % (AI_FINDER_URL, MOCK_MID_URL, OFFICIAL_DISCLOSURE, MOCK_BOTTOM_URL, OFFICIAL_DISCLOSURE)


def main():
    os.makedirs(PREVIEWS, exist_ok=True)
    proc, base = start_server()
    origin = base
    try:
        html = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
        cfg_src = open(os.path.join(ROOT, "config.js"), encoding="utf-8").read()
        app_src = open(os.path.join(ROOT, "app.js"), encoding="utf-8").read()
        robots = open(os.path.join(ROOT, "robots.txt"), encoding="utf-8").read()
        sitemap = open(os.path.join(ROOT, "sitemap.xml"), encoding="utf-8").read()

        # ---------- static files & SEO ----------
        check("static.files", "핵심 파일 존재 (index/styles/app/config/robots/sitemap/.nojekyll/a2hs/manifest/icons)",
              all(os.path.exists(os.path.join(ROOT, f)) for f in
                  ["index.html", "styles.css", "app.js", "config.js", "robots.txt", "sitemap.xml", ".nojekyll",
                   "a2hs.js", "manifest.webmanifest", "favicon.svg", "icons/icon-192.png", "icons/icon-512.png",
                   "icons/apple-touch-icon.png", "previews/og.png"]))
        check("seo.title", "title에 주제·브랜드 (2027 자동차세 연납·할부·차세아낀표)",
              "2027" in html and "자동차세" in html and "연납" in html and "할부" in html and "차세아낀표" in html and "<title>" in html)
        check("seo.description", "meta description: 2027·80원·140원·200원·차령·4.58%·13만원·원리금균등",
              all(x in html for x in ['name="description"', "2027", "80원", "140원", "200원", "차령", "4.58%", "13만원", "원리금균등"]))
        check("seo.keywords", "meta keywords (자동차세 계산기·연납·차령 경감·할부 이자)",
              all(x in html for x in ['name="keywords"', "자동차세 계산기", "자동차세 연납", "차령 경감", "자동차 할부"]))
        check("seo.canonical", "canonical = 배포 URL", f'rel="canonical" href="{DEPLOY_URL}"' in html)
        check("seo.og", "OG title/description/url/image/type/locale ko_KR", all(x in html for x in [
            'property="og:type" content="website"', f'property="og:url" content="{DEPLOY_URL}"',
            f'property="og:image" content="{DEPLOY_URL}previews/og.png"', 'property="og:locale" content="ko_KR"',
            'property="og:title"', 'property="og:description"']))
        check("seo.twitter", "twitter summary_large_image + image", 'name="twitter:card" content="summary_large_image"' in html
              and f'name="twitter:image" content="{DEPLOY_URL}previews/og.png"' in html)
        check("seo.verify_meta", "google-site-verification meta tag", '<meta name="google-site-verification" content="mgAqCzNkf-Hafx-MFRhesnmiX5JUXHTx2pTtI01GIb0" />' in html)
        check("seo.robots_meta", "meta robots index,follow", 'name="robots" content="index, follow"' in html)
        check("seo.robots_txt", "robots.txt Allow + Sitemap", "Allow: /" in robots and "car-tax-installment-calc/sitemap.xml" in robots)
        check("seo.sitemap", "sitemap.xml loc + lastmod 2026-12-25", f"<loc>{DEPLOY_URL}</loc>" in sitemap and f"<lastmod>{TODAY}</lastmod>" in sitemap)

        # ---------- JSON-LD ----------
        scripts = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        faq_ld = None; app_ld = None; ld_ok = True
        for s in scripts:
            try:
                obj = json.loads(s)
            except Exception:
                ld_ok = False
                continue
            if obj.get("@type") == "FAQPage":
                faq_ld = obj
            if obj.get("@type") == "WebApplication":
                app_ld = obj
        check("jsonld.valid", "JSON-LD 2블록 모두 유효한 JSON", ld_ok and len(scripts) == 2)
        check("jsonld.faq_count", "JSON-LD FAQPage 10문항", faq_ld is not None and len(faq_ld["mainEntity"]) == 10,
              len(faq_ld["mainEntity"]) if faq_ld else 0)
        check("jsonld.webapp", "JSON-LD WebApplication (url·FinanceApplication·KRW·무료)",
              app_ld is not None and app_ld.get("url") == DEPLOY_URL
              and app_ld.get("applicationCategory") == "FinanceApplication"
              and app_ld.get("offers", {}).get("priceCurrency") == "KRW")

        # ---------- config sanity ----------
        check("config.paidkit_enabled", "config.js: paidKit enabled:true + AI 진단기 URL",
              "paidKit" in cfg_src and "enabled: true" in cfg_src and AI_FINDER_URL in cfg_src)
        check("config.coupang_slots_on", "config.js: coupangMidBanner·coupangBanner enabled:true · ?subid=webtool 링크 2종 · 공식 대가성 문구",
              "coupangMidBanner" in cfg_src and "coupangBanner" in cfg_src
              and len(re.findall(r"enabled: true", cfg_src)) == 3
              and "enabled: false" not in cfg_src and "url: ''" not in cfg_src
              and len(re.findall(r"url: 'https://link\.coupang\.com/a/[A-Za-z0-9]+\?subid=webtool'", cfg_src)) == 2
              and MID_URL in cfg_src and BOTTOM_URL in cfg_src
              and cfg_src.count(OFFICIAL_DISCLOSURE) == 2)
        check("config.policy", "app.js POLICY: cc 80/140/200·evFlat 100000·edu 0.30·reduction 5%/50%·연납 이자율 0.05·365일",
              all(x in app_src for x in ["rate: 80", "rate: 140", "rate: 200", "evFlat: 100000",
                                          "eduRate: 0.30", "reductionStepPct: 5", "reductionMaxPct: 50",
                                          "interestRate: 0.05", "daysInYear: 365"]))
        check("config.prepay_windows", "연납 시기 4구간: 334/275/184/92일 · 1~9월 16일~말일",
              all(x in app_src for x in ["days: 334", "days: 275", "days: 184", "days: 92",
                                          "1월 16~31일", "3월 16~31일", "6월 16~30일", "9월 16~30일"]))
        check("sources.official_links", "출처 섹션: 위택스·서울 이택스·행정안전부·국가법령정보센터(지방세법·시행령) + 확인일",
              all(x in html for x in ["wetax.go.kr", "etax.seoul.go.kr", "mois.go.kr", "law.go.kr/법령/지방세법",
                                      "law.go.kr/법령/지방세법시행령", "2026-12-25 확인"]))
        check("disclaimer.text", "면책 문구: 참고용 모의계산 · 세무·법률·금융 자문 아님 · 위택스/고지서 확인",
              "참고용 모의계산" in html and "세무·법률·금융 자문이 아니며" in html and "위택스" in html and "고지서" in html)

        # ---------- a2hs shared script ----------
        a2hs_local = open(os.path.join(ROOT, "a2hs.js"), "rb").read()
        a2hs_shared = open(SHARED_A2HS, "rb").read()
        check("a2hs.shared_bytes", "a2hs.js가 projects/shared/a2hs.js와 바이트 동일", a2hs_local == a2hs_shared)
        check("a2hs.slot", "index.html에 a2hs 슬롯·스크립트 포함(data-a2hs-lang=ko)",
              'class="a2hs-slot" data-a2hs data-a2hs-lang="ko"' in html and '<script src="a2hs.js"></script>' in html)
        check("a2hs.before_app", "a2hs.js가 app.js보다 먼저 로드", html.index('src="a2hs.js"') < html.index('src="app.js"'))

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            tracker = ConsoleTracker(origin)

            # ===================== Desktop =====================
            ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="ko-KR")
            page = ctx.new_page()
            tracker.attach(page, "desktop")
            page.goto(base + "/", wait_until="load")
            page.wait_for_timeout(300)

            # FAQ JSON-LD ↔ 화면 완전 일치
            page.evaluate("() => document.querySelectorAll('.faq-list details').forEach(d => d.open = true)")
            vis_faq = page.evaluate("""() => [...document.querySelectorAll('.faq-list details')].map(d => ({
                q: d.querySelector('summary').textContent.trim(), a: d.querySelector('p').textContent.trim() }))""")
            match = [m["name"] == vis_faq[i]["q"] and m["acceptedAnswer"]["text"] == vis_faq[i]["a"] for i, m in enumerate(faq_ld["mainEntity"])]
            check("jsonld.faq_match", "JSON-LD FAQ 10문항이 화면 summary/답변과 완전 일치", all(match) and len(vis_faq) == 10, match)
            page.evaluate("() => document.querySelectorAll('.faq-list details').forEach(d => d.open = false)")

            # ---------- default state ----------
            check("ui.h1", "h1 표시 (자동차세·한 장으로)", "자동차세" in page.inner_text("h1") and "한 장으로" in page.inner_text("h1"))
            check("ui.tabs", "2탭: 자동차세 · 연납 / 자동차 할부",
                  page.locator(".tab-btn").count() == 2
                  and "자동차세" in page.inner_text("#tabTax") and "할부" in page.inner_text("#tabLoan"))
            check("ui.tab_default", "기본 활성 탭 = 자동차세 · panelTax 표시 · panelLoan 숨김",
                  page.is_visible("#panelTax") and page.is_hidden("#panelLoan")
                  and page.get_attribute("#tabTax", "aria-selected") == "true"
                  and page.get_attribute("#tabLoan", "aria-selected") == "false")
            check("ui.tax_default", "기본값(1,998cc·2021년 등록·2027년): 389,610원 (본세 299,700 + 교육세 89,910)",
                  page.inner_text("#annualTotal") == "389,610원" and page.inner_text("#annualBase") == "299,700원"
                  and page.inner_text("#eduTax") == "89,910원" and page.inner_text("#baseBefore") == "399,600원",
                  (page.inner_text("#annualTotal"), page.inner_text("#annualBase"), page.inner_text("#eduTax")))
            check("ui.tax_default_meta", "차령 7년차·경감 25% · cc당 200원 · 반기 부담 194,805원",
                  "7년차" in page.inner_text("#ageInfo") and "25%" in page.inner_text("#ageInfo")
                  and "200원" in page.inner_text("#ccRateInfo") and page.inner_text("#halfPay") == "194,805원",
                  (page.inner_text("#ageInfo"), page.inner_text("#ccRateInfo"), page.inner_text("#halfPay")))

            # prepay bars default
            bars = page.locator("#prepayBars .prepay-row")
            check("ui.bars_count", "연납 시기별 막대 4개 (1·3·6·9월)", bars.count() == 4)
            keys = [bars.nth(i).get_attribute("data-key") for i in range(bars.count())]
            check("ui.bars_order", "막대 순서 = jan → mar → jun → sep", keys == ["jan", "mar", "jun", "sep"], keys)
            defs = ref_prepay(389610)
            dom_savings = {}
            for i in range(bars.count()):
                row = bars.nth(i)
                txt = row.locator(".prepay-saving").inner_text()
                dom_savings[row.get_attribute("data-key")] = txt
            exp_txt = {k: "−" + f"{v:,}원" for k, v in defs.items()}
            check("ui.bars_savings", "기본값 절약액: 1월 17,820 · 3월 14,670 · 6월 9,820 · 9월 4,910",
                  dom_savings == exp_txt, dom_savings)
            check("ui.bars_best_mark", "1월 막대 is-best · 100% 폭 / 나머지 상대 폭(82%·55%·28% 내외)",
                  "is-best" in bars.nth(0).get_attribute("class")
                  and "width:100%" in bars.nth(0).locator(".prepay-fill").get_attribute("style")
                  and "width:82%" in bars.nth(1).locator(".prepay-fill").get_attribute("style")
                  and "width:55%" in bars.nth(2).locator(".prepay-fill").get_attribute("style")
                  and "width:28%" in bars.nth(3).locator(".prepay-fill").get_attribute("style"),
                  [bars.nth(i).locator(".prepay-fill").get_attribute("style") for i in range(4)])
            check("ui.bars_best_text", "가장 유리 안내 = 1월 연납 17,820원 절약 (4.58%)",
                  "1월 연납" in page.inner_text("#bestOption") and "17,820원" in page.inner_text("#bestOption")
                  and "4.58%" in page.inner_text("#bestOption"), page.inner_text("#bestOption"))
            check("ui.bars_rates", "공제율 표시: 4.58% · 3.77% · 2.52% · 1.26%",
                  all(r in page.inner_text("#prepayBars") for r in ["4.58%", "3.77%", "2.52%", "1.26%"]))
            check("ui.bars_note", "6·9월은 2기분 대상·10만원 미만 1·3월만 안내", "제2기분" in page.inner_text("#prepayNote")
                  and "10만원 미만" in page.inner_text("#prepayNote"))
            check("ui.jan_extension_note", "2027년 1월 31일(일) → 2월 1일(월) 연장 안내", "2월 1일" in page.inner_text("#prepayBars"))

            # ---------- scenario functions via JS API + Python reference ----------
            cases = [
                ("ice", 998, 2027, 2027), ("ice", 1000, 2027, 2027), ("ice", 1001, 2027, 2027),
                ("ice", 1598, 2018, 2027), ("ice", 1600, 2020, 2027), ("ice", 2000, 2005, 2027),
                ("ice", 3000, 2021, 2027), ("ice", 1998, 2021, 2026), ("ice", 2000, 2014, 2027),
                ("ev", 0, 2024, 2027), ("ice", 600, 2027, 2027)
            ]
            mismatches = []
            for (ct, cc, ry, ty) in cases:
                js = page.evaluate("([ct, cc, ry, ty]) => window.CarTaxApp.calcCarTax({carType: ct, cc: cc, regYear: ry, taxYear: ty})", [ct, cc, ry, ty])
                rf = ref_car_tax(ct, cc, ry, ty)
                for jk, rk in [("baseBefore", "base_before"), ("base", "base"), ("edu", "edu"), ("total", "total")]:
                    if abs(js[jk] - rf[rk]) > 0.5:
                        mismatches.append((ct, cc, ry, ty, jk, js[jk], rf[rk]))
                if ct == "ice" and (js["reductionPct"] != rf["red"] or js["age"] != rf["age"]):
                    mismatches.append((ct, cc, ry, ty, "age/red", (js["age"], js["reductionPct"]), (rf["age"], rf["red"])))
            check("calc.car_tax_reference", f"자동차세 독립모델 일치 {len(cases)}케이스 (경계 1000/1600cc·차령 3~12년·절사·전기차)",
                  not mismatches, mismatches[:5])

            # prepay reference for several totals
            bad = []
            for total in [389610, 104000, 130000, 260000, 415580, 52340, 1287000]:
                jsr = page.evaluate("(t) => window.CarTaxApp.prepaySchedule(t)", total)
                rf = ref_prepay(total)
                for row in jsr:
                    if abs(row["saving"] - rf[row["key"]]) > 0.5:
                        bad.append((total, row["key"], row["saving"], rf[row["key"]]))
                    if abs((row["pay"] + row["saving"]) - total) > 0.5:
                        bad.append((total, row["key"], "pay+saving"))
            check("calc.prepay_reference", "연납 공제 독립모델 일치 (7개 연세액 × 4시기, 절사·납부액 합)", not bad, bad[:5])

            # loan reference
            loan_cases = [(35000000, 5000000, 5.5, 48), (35000000, 5000000, 5.5, 12), (35000000, 5000000, 5.5, 72),
                          (30000000, 0, 0, 24), (25000000, 5000000, 9.9, 36), (40000000, 10000000, 3.0, 60)]
            bad = []
            for (pr, dn, rt, n) in loan_cases:
                js = page.evaluate("([p,d,r,n]) => window.CarTaxApp.calcLoan(p,d,r,n)", [pr, dn, rt, n])
                rf = ref_loan(pr, dn, rt, n)
                if abs(js["monthly"] - rf["monthly"]) > 0.02 or abs(js["interest"] - rf["interest"]) > 0.05 \
                        or abs(js["principal"] - rf["principal"]) > 0.01 or abs(js["totalPay"] - rf["total"]) > 0.05:
                    bad.append((pr, dn, rt, n, round(js["monthly"], 2), round(rf["monthly"], 2)))
            check("calc.loan_reference", "할부 원리금균등 독립모델 일치 6케이스 (12~72개월·0%·9.9%)", not bad, bad[:4])

            # ---------- UI scenarios (fill inputs) ----------
            page.fill("#displacement", "1600"); page.fill("#regYear", "2020"); page.wait_for_timeout(150)
            check("ui.scenario_1600", "1,600cc·2020년 등록(8년차·30%) → 본세 156,800 + 교육세 47,040 = 203,840원",
                  page.inner_text("#annualTotal") == "203,840원" and "8년차" in page.inner_text("#ageInfo")
                  and "30%" in page.inner_text("#ageInfo") and "140원" in page.inner_text("#ccRateInfo"),
                  (page.inner_text("#annualTotal"), page.inner_text("#ageInfo"), page.inner_text("#ccRateInfo")))

            page.fill("#displacement", "2000"); page.fill("#regYear", "2005"); page.wait_for_timeout(150)
            check("ui.scenario_old", "2,000cc·2005년 등록(차령 12년 상한·50%) → 200,000 + 60,000 = 260,000원",
                  page.inner_text("#annualTotal") == "260,000원" and "50%" in page.inner_text("#ageInfo"),
                  (page.inner_text("#annualTotal"), page.inner_text("#ageInfo")))

            page.fill("#displacement", "600"); page.fill("#regYear", "2027"); page.wait_for_timeout(150)
            check("ui.scenario_low", "600cc·2027년 등록(1년차·경감 없음) → 48,000 + 14,400 = 62,400원 · 10만원 미만",
                  page.inner_text("#annualTotal") == "62,400원" and "경감 없음" in page.inner_text("#ageInfo"),
                  (page.inner_text("#annualTotal"), page.inner_text("#ageInfo")))
            check("ui.scenario_low_limit", "10만원 미만: 6·9월 막대 is-limited + 경고 문구",
                  "is-limited" in page.locator(".prepay-row[data-key='jun']").get_attribute("class")
                  and "is-limited" in page.locator(".prepay-row[data-key='sep']").get_attribute("class")
                  and "is-warn" in page.get_attribute("#prepayNote", "class"),
                  page.inner_text("#prepayNote")[:80])

            page.select_option("#carType", "ev"); page.wait_for_timeout(150)
            check("ui.scenario_ev", "전기차: ccField 숨김 · 100,000 + 30,000 = 130,000원 · 정액 표시",
                  page.is_hidden("#ccField") and page.inner_text("#annualTotal") == "130,000원"
                  and page.inner_text("#annualBase") == "100,000원" and page.inner_text("#eduTax") == "30,000원"
                  and "정액" in page.inner_text("#ccRateInfo") and "경감 없음" in page.inner_text("#ageInfo"),
                  (page.inner_text("#annualTotal"), page.inner_text("#ccRateInfo")))
            check("ui.scenario_ev_bars", "전기차 연납 절약: 1월 5,940원 (130,000×334/365×5% 절사)",
                  page.locator(".prepay-row[data-key='jan'] .prepay-saving").inner_text() == "−5,940원",
                  page.locator(".prepay-row[data-key='jan'] .prepay-saving").inner_text())

            page.select_option("#carType", "ice"); page.wait_for_timeout(100)
            page.fill("#displacement", "1998"); page.fill("#regYear", "2021"); page.select_option("#taxYear", "2026"); page.wait_for_timeout(150)
            check("ui.scenario_2026", "과세연도 2026 전환(등록 2021 → 6년차·20%) → 319,680 + 95,900 = 415,580원",
                  page.inner_text("#annualTotal") == "415,580원" and "6년차" in page.inner_text("#ageInfo")
                  and "20%" in page.inner_text("#ageInfo"),
                  (page.inner_text("#annualTotal"), page.inner_text("#ageInfo")))
            page.select_option("#taxYear", "2027"); page.wait_for_timeout(120)

            # query sync
            check("ui.query_sync", "입력 변경 시 URL 쿼리 동기화 (tab=tax&type=ice&cc=1998&ry=2021&ty=2027)",
                  "tab=tax" in page.url and "cc=1998" in page.url and "ry=2021" in page.url and "ty=2027" in page.url, page.url)

            # ---------- copy button ----------
            page.click("#copyTaxBtn"); page.wait_for_timeout(200)
            check("ui.copy_tax", "결과 복사 버튼 → 상태 문구 표시", page.inner_text("#copyTaxStatus").strip() != "",
                  page.inner_text("#copyTaxStatus"))

            # screenshots (default state)
            page.click("#tabTax"); page.wait_for_timeout(150)
            page.screenshot(path=os.path.join(PREVIEWS, "landing.png"), full_page=False)
            page.locator("#taxResult").screenshot(path=os.path.join(PREVIEWS, "result.png"))
            page.locator("#prepayCompare").screenshot(path=os.path.join(PREVIEWS, "compare.png"))
            page.screenshot(path=os.path.join(PREVIEWS, "desktop_full.png"), full_page=True)

            # ===================== Tab 2: loan =====================
            page.click("#tabLoan"); page.wait_for_timeout(200)
            check("loan.tab_switch", "할부 탭 클릭 → panelLoan 표시 · panelTax 숨김 · URL tab=loan",
                  page.is_visible("#panelLoan") and page.is_hidden("#panelTax")
                  and page.get_attribute("#tabLoan", "aria-selected") == "true" and "tab=loan" in page.url)
            check("loan.default", "기본값(3,500만·선수금 500만·5.5%·48개월): 월 697,694원 · 총이자 3,489,324원",
                  page.inner_text("#monthlyPayment") == "697,694원" and page.inner_text("#totalInterest") == "3,489,324원"
                  and page.inner_text("#totalPayment") == "33,489,324원" and page.inner_text("#loanPrincipal") == "30,000,000원",
                  (page.inner_text("#monthlyPayment"), page.inner_text("#totalInterest"), page.inner_text("#totalPayment")))
            check("loan.default_meta", "선수금 비율 14.3% · 이자 비중 10.4% · 회차 미리보기 3줄",
                  page.inner_text("#downPct") == "14.3%" and page.inner_text("#interestShare") == "10.4%"
                  and "137,500원" in page.inner_text("#firstRow") and "원금" in page.inner_text("#midRow")
                  and "원금" in page.inner_text("#lastRow"),
                  (page.inner_text("#downPct"), page.inner_text("#interestShare"), page.inner_text("#firstRow")))

            page.fill("#loanMonths", "12"); page.wait_for_timeout(150)
            r12 = ref_loan(35000000, 5000000, 5.5, 12)
            check("loan.12m", "12개월 → 월 납입액이 48개월보다 크고 총이자는 작음",
                  page.inner_text("#monthlyPayment") == f"{round(r12['monthly']):,}원"
                  and page.inner_text("#totalInterest") == f"{round(r12['interest']):,}원",
                  (page.inner_text("#monthlyPayment"), page.inner_text("#totalInterest")))
            page.fill("#loanMonths", "72"); page.wait_for_timeout(150)
            r72 = ref_loan(35000000, 5000000, 5.5, 72)
            check("loan.72m", "72개월 → 월 납입액 최소 · 총이자 최대 (독립모델 일치)",
                  page.inner_text("#monthlyPayment") == f"{round(r72['monthly']):,}원"
                  and page.inner_text("#totalInterest") == f"{round(r72['interest']):,}원",
                  (page.inner_text("#monthlyPayment"), page.inner_text("#totalInterest")))
            page.fill("#loanMonths", "100"); page.wait_for_timeout(150)
            check("loan.months_range_warn", "개월 수 12~72 밖 → 경고 표시 + 72개월로 계산",
                  page.is_visible("#loanError") and "12~72" in page.inner_text("#loanError"),
                  page.inner_text("#loanError") if page.is_visible("#loanError") else "hidden")
            page.fill("#loanMonths", "48"); page.fill("#downPayment", "40000000"); page.wait_for_timeout(150)
            check("loan.down_exceeds_warn", "선수금 > 차량가 → 경고 표시",
                  page.is_visible("#loanError") and "선수금" in page.inner_text("#loanError"),
                  page.inner_text("#loanError") if page.is_visible("#loanError") else "hidden")
            page.fill("#downPayment", "5000000"); page.fill("#interestRate", "0"); page.wait_for_timeout(150)
            check("loan.zero_rate", "금리 0% → 총이자 0원 · 월 625,000원 (3,000만/48)",
                  page.inner_text("#totalInterest") == "0원" and page.inner_text("#monthlyPayment") == "625,000원",
                  (page.inner_text("#monthlyPayment"), page.inner_text("#totalInterest")))
            page.fill("#interestRate", "5.5"); page.wait_for_timeout(120)
            page.click("#copyLoanBtn"); page.wait_for_timeout(200)
            check("loan.copy", "할부 결과 복사 버튼 → 상태 문구 표시", page.inner_text("#copyLoanStatus").strip() != "",
                  page.inner_text("#copyLoanStatus"))
            page.locator("#panelLoan").screenshot(path=os.path.join(PREVIEWS, "loan.png"))

            # deep link
            page.goto(base + "/?tab=loan&price=30000000&down=3000000&rate=4.9&months=36", wait_until="load")
            page.wait_for_timeout(250)
            rq = ref_loan(30000000, 3000000, 4.9, 36)
            check("loan.deep_link", "딥링크 ?tab=loan&price… → 할부 탭 열림 + 값 반영",
                  page.is_visible("#panelLoan") and page.input_value("#carPrice") == "30000000"
                  and page.input_value("#loanMonths") == "36"
                  and page.inner_text("#monthlyPayment") == f"{round(rq['monthly']):,}원",
                  (page.input_value("#carPrice"), page.inner_text("#monthlyPayment")))
            page.goto(base + "/", wait_until="load"); page.wait_for_timeout(200)

            # ---------- default slots ----------
            check("slots.default_kit_on", "기본: AI 진단기 배너 활성 · 숨김 아님",
                  page.get_attribute("#paid-kit-slot", "data-slot-state") == "active" and page.is_visible("#paid-kit-card"))
            check("slots.default_kit_url", "AI 진단기 링크/rel", page.get_attribute("#paid-kit-cta", "href") == AI_FINDER_URL
                  and page.get_attribute("#paid-kit-cta", "rel") == "noopener")
            check("slots.default_mid_on", "기본: 쿠팡 중간 팁 카드 활성·노출 (enabled:true)",
                  page.get_attribute("#coupang-mid-slot", "data-slot-state") == "active" and page.is_visible("#coupang-mid-card"))
            check("slots.default_mid_link", "중간 카드: ?subid=webtool 링크·rel sponsored·target _blank·대가성 문구",
                  page.get_attribute("#coupang-mid-card", "href") == MID_URL
                  and "noopener" in page.get_attribute("#coupang-mid-card", "rel")
                  and "sponsored" in page.get_attribute("#coupang-mid-card", "rel")
                  and page.get_attribute("#coupang-mid-card", "target") == "_blank"
                  and page.inner_text("#coupang-mid-disclosure") == OFFICIAL_DISCLOSURE,
                  (page.get_attribute("#coupang-mid-card", "href"), page.get_attribute("#coupang-mid-card", "rel")))
            check("slots.default_mid_text", "중간 카드: 아우리넥스 타이어 공기압 주입기 · 21,900원 · 상품평 7,233 · 로켓배송",
                  all(x in page.inner_text("#coupang-mid-card") for x in
                      ["아우리넥스", "타이어 공기압 주입기", "21,900원", "상품평 7,233", "로켓배송"]),
                  page.inner_text("#coupang-mid-card"))
            check("slots.default_mid_caption_size", "중간 카드 대가성 문구 11px 회색 캡션",
                  page.evaluate("() => getComputedStyle(document.querySelector('#coupang-mid-disclosure')).fontSize") == "11px"
                  and page.evaluate("() => getComputedStyle(document.querySelector('#coupang-mid-disclosure')).color") == "rgb(143, 160, 156)")
            check("slots.default_bottom_on", "기본: 쿠팡 하단 배너 활성·노출 (enabled:true)",
                  page.get_attribute("#coupang-banner-slot", "data-slot-state") == "active" and page.is_visible("#coupang-banner"))
            check("slots.default_bottom_link", "하단 배너: ?subid=webtool 링크·rel sponsored·target _blank·대가성 문구",
                  page.get_attribute("#coupang-cta", "href") == BOTTOM_URL
                  and "noopener" in page.get_attribute("#coupang-cta", "rel")
                  and "sponsored" in page.get_attribute("#coupang-cta", "rel")
                  and page.get_attribute("#coupang-cta", "target") == "_blank"
                  and page.inner_text("#coupang-disclosure") == OFFICIAL_DISCLOSURE,
                  (page.get_attribute("#coupang-cta", "href"), page.get_attribute("#coupang-cta", "rel")))
            check("slots.default_bottom_text", "하단 배너: 글로스브로 레인쉴드 발수코팅제 · 8,020원 · 상품평 9,024 · 로켓배송",
                  all(x in page.inner_text("#coupang-banner") for x in
                      ["글로스브로", "레인쉴드", "8,020원", "상품평 9,024", "로켓배송"]),
                  page.inner_text("#coupang-banner"))
            check("slots.default_bottom_disclosure_size", "하단 배너 대가성 문구 11px 회색",
                  page.evaluate("() => getComputedStyle(document.querySelector('#coupang-disclosure')).fontSize") == "11px"
                  and page.evaluate("() => getComputedStyle(document.querySelector('#coupang-disclosure')).color") == "rgb(138, 160, 155)")
            pos_default = page.evaluate("""() => {
                const q = id => { const e = document.getElementById(id); const r = e.getBoundingClientRect(); return {top: Math.round(r.top + window.scrollY), bottom: Math.round(r.bottom + window.scrollY), left: Math.round(r.left), right: Math.round(r.right)}; };
                const c = document.querySelector('#panelTax .dashboard').getBoundingClientRect();
                return { calc: {top: Math.round(c.top + window.scrollY), bottom: Math.round(c.bottom + window.scrollY)}, mid: q('coupang-mid-slot'), kit: q('paid-kit-slot'), bottom: q('coupang-banner-slot') };
            }""")
            check("slots.default_order", "기본 순서: 대시보드 → 중간 카드 → AI 진단기 → 하단 배너 (겹침 없음)",
                  pos_default["mid"]["top"] >= pos_default["calc"]["bottom"] - 2
                  and pos_default["kit"]["top"] >= pos_default["mid"]["bottom"]
                  and pos_default["bottom"]["top"] >= pos_default["kit"]["bottom"], pos_default)
            check("slots.default_no_placeholder_copy", "기본 화면에 안내용 임시 문구('단축 링크 발급 후') 노출 0",
                  "단축 링크 발급 후" not in page.inner_text("body"))
            check("a2hs.api", "window.A2HS 로드 + 버튼 1개 표시 (한국어 '홈 화면에 추가')",
                  page.evaluate("() => !!window.A2HS && typeof window.A2HS.open === 'function'")
                  and page.locator(".a2hs-btn").count() == 1 and page.is_visible(".a2hs-btn")
                  and "홈 화면에 추가" in page.inner_text(".a2hs-btn"))
            page.screenshot(path=os.path.join(PREVIEWS, "slots_stacked.png"), full_page=True)

            tracker_ok = not tracker.console_errors and not tracker.page_errors and not tracker.external_requests and not tracker.failed_requests
            check("desktop.console", "데스크톱 콘솔 에러 0", not tracker.console_errors, tracker.console_errors[:4])
            check("desktop.pageerror", "데스크톱 페이지 예외 0", not tracker.page_errors, tracker.page_errors[:4])
            check("desktop.external", "외부 요청 0 (로컬 서버만)", not tracker.external_requests, tracker.external_requests[:4])
            check("desktop.failed", "실패 요청 0", not tracker.failed_requests, tracker.failed_requests[:4])
            ctx.close()

            # ===================== Mobile 390 =====================
            mctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, locale="ko-KR")
            mp = mctx.new_page()
            mtracker = ConsoleTracker(origin); mtracker.attach(mp, "mobile")
            mp.goto(base + "/", wait_until="load")
            mp.wait_for_timeout(300)
            check("mobile.tabbar", "모바일 390: 탭 2개 한 줄 배치(폭 이내)",
                  mp.evaluate("() => { const r = document.querySelector('.tabbar').getBoundingClientRect(); return r.width <= 390 && r.left >= 0; }"))
            no_overflow(mp, "tax_390")
            check("mobile.coupang_cards", "모바일 390: 중간 카드·하단 배너 노출 · 화면 폭 이내",
                  mp.is_visible("#coupang-mid-card") and mp.is_visible("#coupang-banner")
                  and mp.evaluate("() => ['coupang-mid-card','coupang-banner'].every(id => { const r = document.getElementById(id).getBoundingClientRect(); return r.left >= 0 && r.right <= 390 && r.width > 200; })"))
            check("mobile.disclosure_visible", "모바일 390: 대가성 문구 2곳 노출 · 11px",
                  mp.inner_text("#coupang-mid-disclosure") == OFFICIAL_DISCLOSURE and mp.inner_text("#coupang-disclosure") == OFFICIAL_DISCLOSURE
                  and mp.evaluate("() => getComputedStyle(document.querySelector('#coupang-mid-disclosure')).fontSize") == "11px"
                  and mp.evaluate("() => getComputedStyle(document.querySelector('#coupang-disclosure')).fontSize") == "11px")
            mp.locator("#coupang-mid-slot").screenshot(path=os.path.join(PREVIEWS, "mobile_coupang_mid.png"))
            mp.locator("#coupang-banner-slot").screenshot(path=os.path.join(PREVIEWS, "mobile_coupang_bottom.png"))
            mp.screenshot(path=os.path.join(PREVIEWS, "mobile_landing.png"))
            mp.locator("#taxResult").screenshot(path=os.path.join(PREVIEWS, "mobile_result.png"))
            mp.locator("#prepayCompare").screenshot(path=os.path.join(PREVIEWS, "mobile_compare.png"))
            mp.click("#tabLoan"); mp.wait_for_timeout(150)
            no_overflow(mp, "loan_390")
            mp.locator("#panelLoan").screenshot(path=os.path.join(PREVIEWS, "mobile_loan.png"))
            heights = mp.evaluate("""() => [...document.querySelectorAll('.tab-btn, .btn, input[type=number], select')].filter(e => e.offsetParent !== null).map(e => Math.round(e.getBoundingClientRect().height))""")
            check("mobile.touch_targets", "주요 버튼·입력 터치 높이 44px 이상", all(h >= 44 for h in heights) and len(heights) >= 6,
                  (min(heights) if heights else None, len(heights)))
            check("mobile.console", "모바일 콘솔 에러 0", not mtracker.console_errors, mtracker.console_errors[:4])
            check("mobile.pageerror", "모바일 페이지 예외 0", not mtracker.page_errors, mtracker.page_errors[:4])
            mctx.close()

            # ===================== Mobile 320 =====================
            tctx = browser.new_context(viewport={"width": 320, "height": 700}, device_scale_factor=2, locale="ko-KR")
            tp = tctx.new_page()
            tt = ConsoleTracker(origin); tt.attach(tp, "mobile320")
            tp.goto(base + "/", wait_until="load")
            tp.wait_for_timeout(300)
            no_overflow(tp, "tax_320")
            check("mobile320.coupang_cards", "모바일 320: 중간 카드·하단 배너 노출 · 화면 폭 이내",
                  tp.is_visible("#coupang-mid-card") and tp.is_visible("#coupang-banner")
                  and tp.evaluate("() => ['coupang-mid-card','coupang-banner'].every(id => { const r = document.getElementById(id).getBoundingClientRect(); return r.left >= 0 && r.right <= 320 && r.width > 180; })"))
            tp.click("#tabLoan"); tp.wait_for_timeout(150)
            no_overflow(tp, "loan_320")
            tp.screenshot(path=os.path.join(PREVIEWS, "mobile_320.png"))
            check("mobile320.console", "320px 콘솔 에러 0", not tt.console_errors and not tt.page_errors, (tt.console_errors + tt.page_errors)[:3])
            tctx.close()

            # ===================== Mock-enabled slots =====================
            sctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="ko-KR")
            sctx.add_init_script(MOCK_CONFIG_JS)
            sp = sctx.new_page()
            stracker = ConsoleTracker(origin); stracker.attach(sp, "slots")
            sp.goto(base + "/", wait_until="load")
            sp.wait_for_timeout(300)
            check("slots.mock_mid_active", "모의 활성: 중간 팁 카드 노출", sp.get_attribute("#coupang-mid-slot", "data-slot-state") == "active" and sp.is_visible("#coupang-mid-card"))
            check("slots.mock_mid_link", "중간 카드 링크·rel·대가성 문구", sp.get_attribute("#coupang-mid-card", "href") == MOCK_MID_URL
                  and "noopener" in sp.get_attribute("#coupang-mid-card", "rel") and "sponsored" in sp.get_attribute("#coupang-mid-card", "rel")
                  and sp.get_attribute("#coupang-mid-card", "target") == "_blank"
                  and sp.inner_text("#coupang-mid-disclosure") == OFFICIAL_DISCLOSURE)
            check("slots.mock_mid_caption_size", "대가성 문구 11px 회색 캡션", sp.evaluate("() => getComputedStyle(document.querySelector('#coupang-mid-disclosure')).fontSize") == "11px")
            check("slots.mock_bottom_active", "모의 활성: 하단 쿠팡 배너 노출", sp.get_attribute("#coupang-banner-slot", "data-slot-state") == "active" and sp.is_visible("#coupang-banner"))
            check("slots.mock_bottom_link", "하단 배너 링크·rel·대가성 문구", sp.get_attribute("#coupang-cta", "href") == MOCK_BOTTOM_URL
                  and "sponsored" in sp.get_attribute("#coupang-cta", "rel") and sp.inner_text("#coupang-disclosure") == OFFICIAL_DISCLOSURE)
            check("slots.mock_bottom_disclosure_size", "하단 배너 고지 11px", sp.evaluate("() => getComputedStyle(document.querySelector('#coupang-disclosure')).fontSize") == "11px")
            check("slots.mock_kit_active", "모의 활성: AI 진단기 배너 노출", sp.is_visible("#paid-kit-cta") and sp.get_attribute("#paid-kit-cta", "href") == AI_FINDER_URL)

            pos = sp.evaluate("""() => {
                const q = id => { const e = document.getElementById(id); const r = e.getBoundingClientRect(); return {top: Math.round(r.top + window.scrollY), bottom: Math.round(r.bottom + window.scrollY)}; };
                const c = document.querySelector('#panelTax .dashboard').getBoundingClientRect();
                return { calc: {top: Math.round(c.top + window.scrollY), bottom: Math.round(c.bottom + window.scrollY)}, mid: q('coupang-mid-slot'), kit: q('paid-kit-slot'), bottom: q('coupang-banner-slot') };
            }""")
            check("slots.order_mid_below_calc", "중간 카드가 입력·결과 대시보드 아래(스크롤 동선 중간)", pos["mid"]["top"] >= pos["calc"]["bottom"] - 2, pos)
            check("slots.order_stack", "AI 진단기 → 하단 배너 순서 · 겹침 없음", pos["kit"]["top"] >= pos["mid"]["bottom"] and pos["bottom"]["top"] >= pos["kit"]["bottom"], pos)
            sp.locator("#coupang-mid-card").screenshot(path=os.path.join(PREVIEWS, "coupang_mid_card.png"))
            sp.screenshot(path=os.path.join(PREVIEWS, "slots_enabled.png"), full_page=True)
            check("slots.console", "슬롯 활성 콘솔 에러 0", not stracker.console_errors, stracker.console_errors[:4])
            sctx.close()

            # ---------- previews ----------
            from PIL import Image
            og_path = os.path.join(PREVIEWS, "og.png")
            im = Image.open(og_path)
            check("preview.og", "OG 이미지 previews/og.png (1200×630)", im.size == (1200, 630) and os.path.getsize(og_path) > 8000, f"{im.size} {os.path.getsize(og_path)}b")
            for f in ["landing.png", "result.png", "compare.png", "desktop_full.png", "loan.png", "mobile_landing.png",
                      "mobile_result.png", "mobile_compare.png", "mobile_loan.png", "mobile_320.png",
                      "slots_stacked.png", "slots_enabled.png", "coupang_mid_card.png",
                      "mobile_coupang_mid.png", "mobile_coupang_bottom.png"]:
                check("preview." + f.replace(".", "_"), f"스크린샷 previews/{f}",
                      os.path.exists(os.path.join(PREVIEWS, f)) and os.path.getsize(os.path.join(PREVIEWS, f)) > 3000)

            browser.close()
    finally:
        try:
            proc.terminate()
        except Exception:
            pass

    passed = sum(1 for r in results if r["ok"])
    total = len(results)
    metrics["passed"] = passed; metrics["total"] = total
    report = {"tool": "car-tax-installment-calc", "date": TODAY, "passed": passed, "total": total,
              "failed": [r for r in results if not r["ok"]], "results": results, "metrics": metrics}
    with open(REPORT_PATH, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    print(f"\n== {passed}/{total} passed ==")
    for r in results:
        if not r["ok"]:
            print("FAILED:", r["id"], r["name"], "::", r["detail"])
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())

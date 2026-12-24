# 차세아낀표 — 2027 자동차세 연납 할인 & 자동차 할부 이자 계산기

무료 웹툴. GitHub Pages `koreansumilim/car-tax-installment-calc` → https://koreansumilim.github.io/car-tax-installment-calc/

## 구성

- `index.html` — 민트·스카이·레몬 파스텔, **2탭 대시보드**(자동차세·연납 / 자동차 할부) + **연납 시기별 절약 막대 비교**. `<head>`에 `google-site-verification`, OG/Twitter, JSON-LD(FAQPage 10문항 + WebApplication).
- `styles.css` — 2탭 대시보드·절약 막대·프로모 카드, 모바일 390·320px 대응.
- `app.js` — `window.CarTaxApp` 계산 엔진. 상단 `POLICY`에 2027-01-01 기준 정리.
- `config.js` — `window.CAR_TAX_CONFIG`. `paidKit`(AI 부수익 진단기, enabled:true), `coupangMidBanner`·`coupangBanner`(2026-12-25 1팀 쿠팡 파트너스 단축 링크 반영 · enabled:true · `?subid=webtool`).
- `a2hs.js` — `projects/shared/a2hs.js`와 바이트 동일한 홈 화면 바로가기 버튼. `favicon.svg`, `manifest.webmanifest`, `icons/`.
- `tests/verify.py` — 로컬 Playwright 검증(114항목) → `tests/report.json`.
- `previews/` — og.png(1200×630) 및 스크린샷.
- `robots.txt`, `sitemap.xml`(lastmod 2026-12-25), `.nojekyll`.

## 기준 (확인일 2026-12-25 · 2027-01-01 시행)

- 비영업용 승용차 세율: 1,000cc 이하 cc당 80원 · 1,600cc 이하 140원 · 1,600cc 초과 200원 (지방세법 제127조 제1항 제1호)
- 차령 경감: 최초 등록 3년차부터 연 5% · 최대 50%(12년차 이상). 기분세액 = A/2 − (A/2 × 5%)(n−2), n = 차령 2~12 (같은 조 제2호)
- 지방교육세: 자동차세 본세의 30% (지방세법 제151조)
- 전기·수소차 등(배기량 없음): 정액 100,000원 + 지방교육세 30,000원 = 130,000원
- 연납 공제: 지방세법 제128조 제3항 · 시행령 제125조 제6항(연 5%) → 남은 기간/365 × 5%
  - 1월 16~31일: 334/365 × 5% ≈ 4.575% (2027년 1월 31일 일요일 → 2월 1일까지 연장 가능)
  - 3월 16~31일: 275/365 × 5% ≈ 3.767%
  - 6월 16~30일: 184/365 × 5% ≈ 2.521% (제2기분 대상)
  - 9월 16~30일: 92/365 × 5% ≈ 1.260% (제2기분 대상)
  - 10원 미만 절사 · 연세액 10만원 미만 차량은 1월·3월 연납만 가능
  - 2027년 1월 연납 공제율은 행정안전부 2027년 안내 미발표 상태 → 현행 시행령 5% 기준, 신청 전 위택스 공지 확인 안내
- 자동차 할부: 원리금균등 `M = P×r ÷ (1−(1+r)^−n)` (P = 차량가 − 선수금, r = 연 금리/12, n = 12~72개월), 총이자 = M×n − P

## 배너

| 슬롯 | 상태 | 위치 |
| --- | --- | --- |
| `paidKit` (AI 부수익 1분 진단기) | `enabled: true` | 하단 `#paid-kit-slot` |
| `coupangMidBanner` | `enabled: true` · `https://link.coupang.com/a/jKV0moSAay?subid=webtool` | 자동차세 대시보드 아래 `#coupang-mid-slot` (에디터 추천 팁 카드 · 아우리넥스 휴대용 셀프 타이어 공기압 주입기 · 21,900원 · 상품평 7,233 · 로켓배송 · 대가성 문구 11px 회색) |
| `coupangBanner` | `enabled: true` · `https://link.coupang.com/a/jKV3g23IUS?subid=webtool` | 하단 `#coupang-banner-slot` (글로스브로 레인쉴드 유리발수코팅제 · 8,020원 · 상품평 9,024 · 로켓배송 · 대가성 문구 11px 회색) |

두 카드 모두 `target="_blank"` · `rel="noopener sponsored"` · 공식 대가성 문구(`이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다.`)가 그대로 노출됩니다. 단축 링크는 1팀(`@limsumi58`)이 2026-12-25 발급·302(`lptag=AF9249149`·`subid=webtool`) 검증한 것입니다.

## 검증

```bash
python3 tests/verify.py   # 114/114
```

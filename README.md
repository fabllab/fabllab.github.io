# FABL Product Lab — 9개국어 제품 분석 사이트 (`fabllab/fabllab.github.io`)

애터미 제품을 **성분 · 배합 · 기술 · 근거 · 주의** 다섯 층으로 읽는 독립 분석 사이트입니다.
공식 상세페이지를 복사하지 않고, 공개 자료(라벨·성분표·제조사 공시·규제 고시·공개 연구)만으로 정리합니다.

- 🌐 라이브: **https://lab.atomyfabl.com/** (GitHub Pages, `gh-pages` 브랜치)
- 🗂 저장소: https://github.com/fabllab/fabllab.github.io
- 📰 글 목록 JSON: **https://lab.atomyfabl.com/posts.json**
- 🌍 언어: `ko` `tr` `bg` `ru` `de` `ar` `th` `fa` `ky` (아랍어·페르시아어는 RTL)

---

## 1. 구조

```
fabllab-blog/
├── build.py                     # 정적 사이트 생성기 (파이썬 표준 라이브러리만 사용)
├── deploy.sh                    # 빌드 → main 푸시 → gh-pages 미러 푸시 (--force 없음)
├── content/
│   ├── about.json               # 연구소 소개 페이지 문구 (9개국어)
│   └── <lang>/*.md              # 언어별 글 (markdown + YAML frontmatter)
├── assets/
│   ├── 001-what-we-analyze/     # 글 대표 이미지 (모든 언어가 같은 이미지 공유)
│   └── og-default.png           # 기본 OG 이미지 (1200×630)
├── static/
│   ├── style.css                # 사이트 스타일 (클린 화이트 · 딥 틸 · 민트 · 앰버)
│   ├── favicon.svg · icon-*.png · apple-touch-icon.png
│   └── manifest.webmanifest     # PWA
├── tools/make_images.py         # 아이콘·OG·도해 이미지 생성 (Pillow 필요, 1회 실행)
└── docs/                        # ← build.py가 만드는 결과물 (직접 고치지 않음)
    ├── index.html               # 루트: 언어 선택 + 브라우저 언어 자동 이동
    ├── ko/ · tr/ · … · ky/      # 언어별 홈 · 소개 · 글
    ├── assets/                  # style.css · 아이콘 · 글 이미지
    ├── CNAME                    # lab.atomyfabl.com
    ├── posts.json · sitemap.xml · robots.txt · feed.xml · 404.html · .nojekyll
```

**배포**: `main`(원본 + `docs/`) → `deploy.sh` → `gh-pages`(사이트 루트). GitHub Pages 소스는 `gh-pages` `/`.
**DNS**: Cloudflare `lab.atomyfabl.com` → CNAME `fabllab.github.io` (DNS only).

## 2. 새 글 추가하기

### ① 이미지 → `assets/<slug>/`

`img-1.png`(또는 `.webp`, 1200×630 권장)을 넣습니다. 모든 언어 글이 같은 이미지를 가리킵니다.

### ② 글 파일 → `content/<lang>/<slug>.md`

```markdown
---
title: "제품명 — 무엇을 확인했나"
date: 2026-12-31
category: health          # health | skincare | household | compare | guide
slug: "002-product-name"
summary: "카드와 검색 결과에 보여 줄 한두 문장."
tags: [성분, 배합, 근거]
lang: ko
---

# 제목

![대표 이미지](img-1.png)

## 1. 성분

본문…
```

`category`는 홈의 카테고리 필터(전체 / 건강기능식품 / 스킨케어 / 생활용품 / 비교·분석 / 분석 가이드)에 그대로 쓰입니다.
9개 언어로 같은 `slug`를 쓰면 언어 전환 링크와 `hreflang`이 자동으로 이어집니다.

## 3. 제품 분석 전용 블록

글 본문에서 `:::`로 감싸 쓰면 전용 상자로 렌더됩니다. (중첩은 지원하지 않습니다.)

| 블록 | 쓰임 |
|---|---|
| `:::spec 제목` … `:::` | 성분·스펙 표 감싸기 (표는 그 안에 마크다운 표로) |
| `:::pros 제목` / `:::cons 제목` | 좋은 점 / 아쉬운 점 |
| `:::caution 제목` | 먼저 확인할 주의사항 (앰버 톤) |
| `:::compare 제목` + `===` | 공식 스펙 vs 심층 분석 2단 비교 (가운데 `===`로 나눔) |
| `:::sources 제목` | 참고 출처 |
| `:::note 제목` | 고지·안내 |

```markdown
:::compare 공식 스펙 vs 심층 분석
## 공식 상세페이지가 말하는 것
- …
===
## 심층 분석에서 더 보는 것
- …
:::
```

## 4. 필요한 기능 (모두 내장)

- 9개국어 홈 · 소개 · 글, `ar`/`fa` RTL, 언어별 `hreflang`
- 홈 카테고리 필터(JS, 서버 불필요)
- SNS 공유 바 — WhatsApp · Viber · Facebook · Telegram · 링크 복사 · 모바일 기본 공유 (9개국어 라벨)
- `posts.json`, `sitemap.xml`, `robots.txt`, 언어별 `feed.xml`, `404.html`, PWA `manifest.webmanifest`, OG/Twitter 메타
- GA4·OneSignal·Search Console은 **넣지 않았습니다** (기존 `blog.atomyfabl.com` 계정과 분리. 필요할 때 별도 등록)

## 5. 자동 작업(피클 등)이 지킬 것

- 시작 전 `git pull --rebase origin main`. 강제 푸시(`--force`) 금지.
- 새 글은 `content/<lang>/` 와 `assets/<slug>/` 에만 추가합니다. `build.py`·`deploy.sh`·`static/`·`content/about.json`은 사용자 요청 없이 고치지 않습니다.
- **확인되지 않은 성분 수치·효능·후기를 쓰지 않습니다.** 공개 자료에 없는 값은 '확인 불가'로 적습니다.
- `docs/`는 생성물이므로 직접 고치지 않고 `python3 build.py`로 다시 만듭니다. 빌드는 깨진 링크 0건일 때만 통과합니다.

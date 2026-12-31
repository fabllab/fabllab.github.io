#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""FABL Product Lab — static site builder (Python standard library only).

Reads Markdown articles from content/<lang>/*.md and writes the complete static
website into docs/ (published to the `gh-pages` branch by deploy.sh).

Usage:
    python3 build.py                       # build docs/ for https://lab.atomyfabl.com
    python3 build.py --base-url URL        # build for another site root
    python3 build.py --serve 8000          # build, then preview at http://localhost:8000/

Adding an article (any of the 9 languages):
    content/<lang>/<slug>.md with YAML frontmatter:
        ---
        title: "..."
        date: 2026-12-30
        category: health | skincare | household | compare | guide
        slug: "002-product-name"
        summary: "..."
        tags: [성분, 배합, 근거]
        lang: ko
        ---

Product-analysis blocks available inside an article body:
    :::spec 성분·스펙표          (a panel around a markdown table)
    :::
    :::pros 좋은 점
    - ...
    :::
    :::cons 아쉬운 점
    :::
    :::caution 먼저 확인할 것
    :::
    :::compare 공식 스펙 vs 심층 분석
    ## 공식 상세페이지가 말하는 것
    - ...
    ===
    ## 심층 분석에서 더 보는 것
    - ...
    :::
    :::sources 참고 출처
    :::
    :::note 고지
    :::
"""
from __future__ import annotations

import argparse
import functools
import html
import json
import re
import shutil
import sys
from datetime import date as _date
from pathlib import Path
from urllib.parse import urlparse, quote, unquote

ROOT = Path(__file__).resolve().parent
CONTENT_DIR = ROOT / "content"
ASSETS_DIR = ROOT / "assets"
STATIC_DIR = ROOT / "static"
OUT_DIR = ROOT / "docs"

DEFAULT_BASE_URL = "https://lab.atomyfabl.com"
DEFAULT_CNAME = "lab.atomyfabl.com"
ADSENSE_CLIENT = "ca-pub-2593360757733558"


def render_adsense_head() -> str:
    """Google AdSense auto-ads — injected once into <head> of every generated page."""
    return (
        f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={ADSENSE_CLIENT}" crossorigin="anonymous"></script>\n'
    )


# Manual AdSense units created for lab.atomyfabl.com (atomytr01@gmail.com account):
#   lab-top-display      display, responsive   — before the first analysis section
#   lab-mid-inarticle    in-article, fluid     — before the <h2> nearest 50% of the body
#   lab-bottom-display   display, responsive   — end of body, just before the share bar
ADSENSE_UNITS = {
    "top": {"slot": "7130556411", "layout": "display"},
    "mid": {"slot": "1546368889", "layout": "inarticle"},
    "bottom": {"slot": "8252066399", "layout": "display"},
}

# First top-level <h2> of an article body is the summary section in the product
# analyses; it reads as a summary in every supported language.
SUMMARY_HEADING_HINTS = (
    "요약", "summary", "özet", "резюме", "кратко", "zusammenfassung",
    "in 30 sekunden", "الخلاصة", "ملخّص", "ملخص", "สรุป", "خلاصه", "жыйынтык",
)

_AD_TAG_SCAN_RE = re.compile(r"<div\b|</div\s*>|<h2\b[^>]*>", re.IGNORECASE)


def render_ad_slot(kind: str) -> str:
    """One lab-styled manual AdSense slot (the loader lives once in <head>)."""
    unit = ADSENSE_UNITS[kind]
    if unit["layout"] == "inarticle":
        ins = (
            '<ins class="adsbygoogle" style="display:block; text-align:center;" '
            'data-ad-layout="in-article" data-ad-format="fluid" '
            f'data-ad-client="{ADSENSE_CLIENT}" data-ad-slot="{unit["slot"]}"></ins>'
        )
    else:
        ins = (
            '<ins class="adsbygoogle" style="display:block" '
            f'data-ad-client="{ADSENSE_CLIENT}" data-ad-slot="{unit["slot"]}" '
            'data-ad-format="auto" data-full-width-responsive="true"></ins>'
        )
    return (
        f'<aside class="ad-slot ad-slot--{kind}" aria-label="Advertisement">'
        '<span class="ad-slot-label" aria-hidden="true">AD</span>'
        f'{ins}'
        '<script>(adsbygoogle = window.adsbygoogle || []).push({});</script>'
        '</aside>\n'
    )


def _visible_len(fragment: str) -> int:
    return len(re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", fragment)))


def inject_article_ads(md_html: str) -> str:
    """Place the three manual AdSense slots inside one article body.

    Only top-level <h2> headings count: headings nested inside analysis panels
    (e.g. the two-column compare panel) are skipped by tracking <div> depth.
    """
    h2s: list[tuple[int, str]] = []
    depth = 0
    for m in _AD_TAG_SCAN_RE.finditer(md_html):
        tag = m.group(0).lower()
        if tag.startswith("</div"):
            depth = max(0, depth - 1)
        elif tag.startswith("<div"):
            depth += 1
        elif depth == 0 and tag.startswith("<h2"):
            close = md_html.find("</h2>", m.end())
            h2s.append((m.start(), md_html[m.end():close] if close != -1 else ""))

    if not h2s:
        return md_html

    first_text = re.sub(r"<[^>]+>", "", h2s[0][1]).strip().lower()
    is_summary = any(hint in first_text for hint in SUMMARY_HEADING_HINTS)
    top_idx = 1 if (is_summary and len(h2s) >= 2) else 0

    inserts: list[tuple[int, str]] = [(h2s[top_idx][0], render_ad_slot("top"))]

    # Middle slot: only on articles with at least 3 top-level <h2> sections.
    if len(h2s) >= 3:
        positions: list[int] = []
        acc = 0
        last = 0
        for pos, _ in h2s:
            acc += _visible_len(md_html[last:pos])
            positions.append(acc)
            last = pos
        total = acc + _visible_len(md_html[last:])
        candidates = [i for i in range(top_idx + 1, len(h2s) - 1)]
        if total and candidates:
            mid_idx = min(candidates, key=lambda i: abs(positions[i] - total / 2))
            share = positions[mid_idx] / total
            if 0.30 <= share <= 0.70:
                inserts.append((h2s[mid_idx][0], render_ad_slot("mid")))

    out = md_html
    for pos, chunk in sorted(inserts, key=lambda item: item[0], reverse=True):
        out = out[:pos] + chunk + out[pos:]
    return out.rstrip() + "\n" + render_ad_slot("bottom")


SITE_NAME = "FABL Product Lab"
SITE_TAGLINE = "Ingredient · Formulation · Technology · Evidence"
DEFAULT_LANG = "ko"
CHARS_PER_MINUTE_BY_LANG = {
    "ko": 480, "tr": 1000, "de": 1000, "bg": 950, "ru": 950, "ky": 950,
    "ar": 900, "fa": 900, "th": 900, "en": 1000,
}
LANGS_ALL_ORDER = ["ko", "tr", "bg", "ru", "de", "ar", "th", "fa", "ky", "en"]
GOOGLE_FONTS_URL = (
    "https://fonts.googleapis.com/css2?"
    "family=Noto+Sans+KR:wght@400;500;700;900&"
    "family=Noto+Sans+Arabic:wght@400;500;700;900&"
    "family=Noto+Sans+Thai:wght@400;500;700;900&"
    "family=Noto+Sans:wght@400;500;700;900&"
    "family=Vazirmatn:wght@400;500;700;900&"
    "display=swap"
)

# --------------------------------------------------------------------------
# Share bar labels (9 languages)
# --------------------------------------------------------------------------
SHARE_I18N = {
    "ko": {"title": "이 글 공유하기", "copy": "링크 복사", "copied": "복사됨!", "share": "공유하기"},
    "tr": {"title": "Bu yazıyı paylaş", "copy": "Bağlantıyı kopyala", "copied": "Kopyalandı!", "share": "Paylaş"},
    "bg": {"title": "Сподели статията", "copy": "Копирай връзката", "copied": "Копирано!", "share": "Сподели"},
    "ru": {"title": "Поделиться статьёй", "copy": "Скопировать ссылку", "copied": "Скопировано!", "share": "Поделиться"},
    "de": {"title": "Beitrag teilen", "copy": "Link kopieren", "copied": "Kopiert!", "share": "Teilen"},
    "ar": {"title": "شارك هذا المقال", "copy": "نسخ الرابط", "copied": "تم النسخ!", "share": "مشاركة"},
    "th": {"title": "แชร์บทความนี้", "copy": "คัดลอกลิงก์", "copied": "คัดลอกแล้ว!", "share": "แชร์"},
    "fa": {"title": "اشتراک‌گذاری این مطلب", "copy": "کپی پیوند", "copied": "کپی شد!", "share": "اشتراک‌گذاری"},
    "ky": {"title": "Бул макаланы бөлүшүү", "copy": "Шилтемени көчүрүү", "copied": "Көчүрүлдү!", "share": "Бөлүшүү"},
    "en": {"title": "Share this article", "copy": "Copy link", "copied": "Copied!", "share": "Share"},
}

SHARE_ICONS = {
    "whatsapp": (
        '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false">'
        '<path d="M12.04 2a9.9 9.9 0 0 0-8.5 14.96L2 22l5.16-1.5A9.9 9.9 0 1 0 12.04 2zm0 18.06a8.1 8.1 0 0 1-4.14-1.13l-.3-.18-3.06.89.9-2.98-.2-.31a8.12 8.12 0 1 1 6.8 3.7zm4.46-6.07c-.24-.12-1.44-.71-1.66-.79-.22-.08-.38-.12-.55.12-.16.24-.63.79-.77.95-.14.16-.28.18-.52.06-.24-.12-1.03-.38-1.96-1.21-.72-.65-1.21-1.44-1.35-1.68-.14-.24-.02-.37.1-.49.11-.11.24-.28.36-.42.12-.14.16-.24.24-.4.08-.16.04-.3-.02-.42-.06-.12-.55-1.32-.75-1.81-.2-.48-.4-.42-.55-.42h-.47c-.16 0-.42.06-.64.3-.22.24-.84.82-.84 2s.86 2.32.98 2.48c.12.16 1.7 2.6 4.12 3.64.58.25 1.03.4 1.38.51.58.18 1.11.16 1.53.1.47-.07 1.44-.59 1.64-1.16.2-.57.2-1.06.14-1.16-.06-.1-.22-.16-.46-.28z"/>'
        "</svg>"
    ),
    "viber": (
        '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false">'
        '<path d="M12 2C6.9 2 2.8 5.6 2.8 10.1c0 2.5 1.3 4.7 3.4 6.2v3.9l3.2-2.1c.8.2 1.7.4 2.6.4 5.1 0 9.2-3.6 9.2-8.1S17.1 2 12 2zm-1.3 4.6c.3 0 .6.2.7.5l.7 1.7c.1.3 0 .6-.2.8l-.5.5c.9 1.6 2.2 2.9 3.8 3.8l.5-.5c.2-.2.5-.3.8-.2l1.7.7c.3.1.5.4.5.7 0 1.4-1.1 2.5-2.5 2.5-4.2 0-7.6-3.4-7.6-7.6 0-1.4 1.1-2.5 2.5-2.5z"/>'
        "</svg>"
    ),
    "facebook": (
        '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false">'
        '<path d="M22 12a10 10 0 1 0-11.56 9.88v-6.99H7.9V12h2.54V9.8c0-2.5 1.49-3.89 3.77-3.89 1.09 0 2.24.2 2.24.2v2.46h-1.26c-1.24 0-1.63.77-1.63 1.56V12h2.78l-.45 2.89h-2.33v6.99A10 10 0 0 0 22 12z"/>'
        "</svg>"
    ),
    "telegram": (
        '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false">'
        '<path d="M21.6 4.3 2.9 11.5c-1 .4-1 1.3 0 1.7l4.6 1.4 1.8 5.6c.2.7.4.9 1.1.9.5 0 .8-.2 1.2-.5l2.5-2.4 4.9 3.6c.9.5 1.5.2 1.7-.8l3.1-14.6c.3-1.2-.5-1.7-1.2-1.4zM8.9 14.1l9.2-5.8c.4-.2.8-.1.5.2l-7.6 6.9-.3 3.3-1.8-4.6z"/>'
        "</svg>"
    ),
    "copy": (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">'
        '<rect x="9" y="9" width="11" height="11" rx="2.2"/><path d="M5 15V5.5A2.5 2.5 0 0 1 7.5 3H17"/>'
        "</svg>"
    ),
    "share": (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">'
        '<path d="M12 15V4"/><path d="m8 7.5 4-4 4 4"/><path d="M5 12v6a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6"/>'
        "</svg>"
    ),
}

BRAND_SVG = (
    '<svg viewBox="0 0 40 40" aria-hidden="true" focusable="false">'
    '<rect x="0" y="0" width="40" height="40" rx="11" fill="#0b2b2d"/>'
    '<path d="M16.2 9h7.6v2.9h-4.6l-.5 4.1h4.4v2.9h-4.8l-.9 6.4a3.1 3.1 0 0 1-3.1 2.7h-1.6l.7-2.9h.6c.3 0 .5-.2.6-.5l.5-3.4-2.9-.9.8-2.8 2.4.7.4-3.3h-1.5z" fill="#7fd3c6"/>'
    '<circle cx="27.4" cy="12" r="2" fill="#e3a94a"/>'
    '<path d="M11 30.5h18" stroke="#7fd3c6" stroke-width="2" stroke-linecap="round" opacity=".55"/>'
    "</svg>"
)

UI_LCL = {
    "ko": "ko-KR", "tr": "tr-TR", "bg": "bg-BG", "ru": "ru-RU", "de": "de-DE",
    "ar": "ar", "th": "th-TH", "fa": "fa-IR", "ky": "ky-KG", "en": "en",
}

# Category filter — order matters (first = default). "guide" holds methodology articles.
CATEGORIES = ["all", "health", "skincare", "household", "compare", "guide"]
CATEGORY_LABELS = {
    "all": {"ko": "전체", "tr": "Tümü", "bg": "Всички", "ru": "Все", "de": "Alle",
            "ar": "الكل", "th": "ทั้งหมด", "fa": "همه", "ky": "Баары", "en": "All"},
    "health": {"ko": "건강기능식품", "tr": "Takviye", "bg": "Хранителни добавки", "ru": "БАДы",
               "de": "Nahrungsergänzung", "ar": "المكمّلات الغذائية", "th": "ผลิตภัณฑ์เสริมอาหาร",
               "fa": "مکمل‌های غذایی", "ky": "Тамактануу кошумчалары", "en": "Supplements"},
    "skincare": {"ko": "스킨케어", "tr": "Cilt bakımı", "bg": "Грижа за кожата", "ru": "Уход за кожей",
                 "de": "Hautpflege", "ar": "العناية بالبشرة", "th": "สกินแคร์",
                 "fa": "مراقبت پوست", "ky": "Тери камкордугу", "en": "Skincare"},
    "household": {"ko": "생활용품", "tr": "Ev ürünleri", "bg": "Домашни продукти", "ru": "Товары для дома",
                  "de": "Haushaltsprodukte", "ar": "منتجات منزلية", "th": "ของใช้ในบ้าน",
                  "fa": "محصولات خانگی", "ky": "Үй буюмдары", "en": "Household"},
    "compare": {"ko": "비교·분석", "tr": "Karşılaştırma", "bg": "Сравнения", "ru": "Сравнения",
                "de": "Vergleiche", "ar": "مقارنات", "th": "เปรียบเทียบ",
                "fa": "مقایسه‌ها", "ky": "Салыштыруу", "en": "Comparisons"},
    "guide": {"ko": "분석 가이드", "tr": "Analiz rehberi", "bg": "Наръчник", "ru": "Руководство",
              "de": "Leitfaden", "ar": "دليل التحليل", "th": "คู่มือวิเคราะห์",
              "fa": "راهنمای تحلیل", "ky": "Анализ жолдомосу", "en": "Analysis guide"},
}

LANGS = [
    {
        "code": "ko",
        "label": "한국어",
        "html_lang": "ko",
        "dir": "ltr",
        "og_locale": "ko_KR",
        "ui": {
            "home_title_plain": "제품을, 성분부터 깊이 읽는 연구소",
            "home_title_html": '제품을, 성분부터<br><span class="accent">깊이 읽는 연구소</span>',
            "home_sub": "공식 상세페이지가 다 말하지 않는 배합·기술·근거·주의사항까지 공개 자료로 확인해 정리합니다. 한국어·터키어·불가리아어·러시아어·독일어·아랍어·태국어·페르시아어·키르기스어·영어 10개 언어.",
            "hero_note": "애터미 공식 사이트가 아닌 독립 분석 사이트입니다. 질병의 진단·치료·예방을 위한 정보가 아니며, 개인별 결과나 수입을 보장하지 않습니다.",
            "principles_title": "우리가 보는 다섯 가지 층",
            "principles": [
                ["성분", "무엇이 들어 있는가 — 표기된 원료명과 1일 섭취량 기준 함량, 부형제·첨가물까지 성분표 그대로 확인합니다."],
                ["배합", "어떻게 조합되었는가 — 함량의 비율과 함께 쓰는 원료의 조합, 흡수와 안정성을 위한 설계를 살핍니다."],
                ["기술", "어떤 공정을 거쳤는가 — 제조사가 공개한 공정·특허·시험 자료를 근거로만 설명하고, 공개되지 않은 부분은 '확인 불가'로 남깁니다."],
                ["근거", "무엇이 뒷받침하는가 — 공개 연구와 규제기관 고시를 인용하고, 원료 연구와 완제품 연구를 구분합니다."],
                ["주의", "누가 조심해야 하는가 — 알레르기, 복용 중인 약, 임신·수유, 수술 전후처럼 먼저 확인할 조건을 앞에 적습니다."],
            ],
            "latest": "분석 글",
            "all_posts": "모든 글",
            "read": "읽기",
            "min_read": "{n}분 읽기",
            "prev": "이전 글",
            "next": "다음 글",
            "back_all": "글 목록으로",
            "posts_count": "{n}편",
            "filter_label": "카테고리",
            "filter_empty": "이 카테고리에는 아직 글이 없습니다. 새 분석 글이 올라오면 자동으로 표시됩니다.",
            "about": "연구소 소개",
            "cta_about": "연구소 소개",
            "cta_post": "분석 기준 읽기",
            "footer_note": "성분 · 배합 · 기술 · 근거 · 주의 — 제품을 공개 자료로 읽습니다.",
            "disclaimer": "FABL Product Lab은 애터미의 공식 사이트가 아닙니다. 이 사이트의 글은 공개된 자료를 정리한 참고 정보이며, 의료 정보나 수입 보장이 아닙니다.",
            "coming_tag": "준비 중",
            "coming_title": "이 언어의 분석 글은 준비 중입니다",
            "coming_body": "곧 이 언어로도 제품 분석 글을 올립니다. 글이 추가되면 이 페이지가 자동으로 채워집니다.",
            "coming_back": "한국어 홈으로",
            "home": "홈",
        },
    },
    {
        "code": "tr",
        "label": "Türkçe",
        "html_lang": "tr",
        "dir": "ltr",
        "og_locale": "tr_TR",
        "ui": {
            "home_title_plain": "Ürünleri içeriğinden başlayarak derinlemesine okuyan laboratuvar",
            "home_title_html": 'Ürünleri içeriğinden başlayarak<br><span class="accent">derinlemesine okuyoruz</span>',
            "home_sub": "Resmî ürün sayfasının anlatmadığı formül, teknoloji, kanıt ve uyarıları açık kaynaklardan kontrol edip düzenliyoruz. Korece, Türkçe, Bulgarca, Rusça, Almanca, Arapça, Tayca, Farsça, Kırgızca ve İngilizce: 10 dil.",
            "hero_note": "Burası Atomy'nin resmî sitesi değil, bağımsız bir inceleme sitesidir. Hastalıkların tanı, tedavi veya önlenmesine yönelik bilgi değildir; kişisel sonuç ya da gelir garantisi vermez.",
            "principles_title": "Baktığımız beş katman",
            "principles": [
                ["İçerik", "Neler var — etikette yazan hammadde adları, günlük alım üzerinden miktarlar, taşıyıcı ve katkı maddeleri."],
                ["Formül", "Nasıl bir araya getirilmiş — miktar oranları, birlikte kullanılan hammaddeler, emilim ve stabilite için yapılan tasarım."],
                ["Teknoloji", "Hangi süreçten geçmiş — yalnızca üreticinin yayımladığı süreç, patent ve test verileriyle anlatır; açıklanmayan kısmı 'doğrulanamadı' olarak bırakırız."],
                ["Kanıt", "Neye dayanıyor — açık araştırmaları ve düzenleyici kurum duyurularını kaynak gösterir; hammadde çalışması ile bitmiş ürün çalışmasını ayırırız."],
                ["Uyarı", "Kimin dikkat etmesi gerekir — alerji, kullanılan ilaçlar, gebelik-emzirme, ameliyat öncesi gibi önce kontrol edilmesi gereken koşulları başa yazarız."],
            ],
            "latest": "İncelemeler",
            "all_posts": "Tüm yazılar",
            "read": "Oku",
            "min_read": "{n} dk okuma",
            "prev": "Önceki yazı",
            "next": "Sonraki yazı",
            "back_all": "Tüm yazılara dön",
            "posts_count": "{n} yazı",
            "filter_label": "Kategori",
            "filter_empty": "Bu kategoride henüz yazı yok. Yeni inceleme eklendiğinde burada otomatik olarak görünecek.",
            "about": "Laboratuvar hakkında",
            "cta_about": "Laboratuvarı tanıyın",
            "cta_post": "İnceleme ölçütlerini okuyun",
            "footer_note": "İçerik · Formül · Teknoloji · Kanıt · Uyarı — ürünleri açık kaynaklardan okuyoruz.",
            "disclaimer": "FABL Product Lab, Atomy'nin resmî sitesi değildir. Yazılar açık kaynaklardan derlenmiş bilgi notlarıdır; tıbbi bilgi veya gelir garantisi değildir.",
            "coming_tag": "Yakında",
            "coming_title": "Bu dildeki incelemeler hazırlanıyor",
            "coming_body": "Yakında bu dilde de ürün incelemeleri yayımlanacak. Yazı eklendiğinde bu sayfa otomatik olarak dolacak.",
            "coming_back": "Korece ana sayfaya git",
            "home": "Ana sayfa",
        },
    },
    {
        "code": "bg",
        "label": "Български",
        "html_lang": "bg",
        "dir": "ltr",
        "og_locale": "bg_BG",
        "ui": {
            "home_title_plain": "Лаборатория, която чете продуктите от съставките навътре",
            "home_title_html": 'Четем продуктите от съставките<br><span class="accent">надълбоко</span>',
            "home_sub": "Проверяваме по публични източници това, което официалната страница не разказва: формула, технология, доказателства и предупреждения. На 10 езика: корейски, турски, български, руски, немски, арабски, тайландски, персийски, киргизки и английски.",
            "hero_note": "Това не е официалният сайт на Atomy, а независим анализ. Информацията не е за диагностика, лечение или профилактика на заболявания и не гарантира индивидуален резултат или доход.",
            "principles_title": "Петте слоя, които разглеждаме",
            "principles": [
                ["Съставки", "Какво съдържа — имената на суровините, количествата спрямо дневния прием, помощните и добавените вещества."],
                ["Формула", "Как са комбинирани — съотношенията, съчетанието с други съставки, дизайна за усвояване и стабилност."],
                ["Технология", "През какъв процес е минал — обясняваме само с публикувани от производителя процеси, патенти и тестове; непубликуваното остава „непотвърдено“."],
                ["Доказателства", "На какво се основава — цитираме публични изследвания и решения на регулаторите и разграничаваме изследвания на съставка от изследвания на готовия продукт."],
                ["Внимание", "Кой трябва да внимава — алергии, приемани лекарства, бременност и кърмене, период около операция: условията за проверка стоят първи."],
            ],
            "latest": "Анализи",
            "all_posts": "Всички статии",
            "read": "Прочети",
            "min_read": "{n} мин четене",
            "prev": "Предишна статия",
            "next": "Следваща статия",
            "back_all": "Обратно към всички статии",
            "posts_count": "{n} статии",
            "filter_label": "Категория",
            "filter_empty": "В тази категория още няма статии. Нов анализ ще се появи тук автоматично.",
            "about": "За лабораторията",
            "cta_about": "За лабораторията",
            "cta_post": "Прочетете критериите",
            "footer_note": "Състав · Формула · Технология · Доказателства · Внимание — четем продуктите по публични източници.",
            "disclaimer": "FABL Product Lab не е официалният сайт на Atomy. Статиите са справочна информация от публични източници, а не медицинска информация или гаранция за доход.",
            "coming_tag": "Очаквайте",
            "coming_title": "Анализите на този език се подготвят",
            "coming_body": "Скоро ще публикуваме продуктови анализи и на този език. Когато статия бъде добавена, страницата се попълва автоматично.",
            "coming_back": "Към корейската начална страница",
            "home": "Начало",
        },
    },
    {
        "code": "ru",
        "label": "Русский",
        "html_lang": "ru",
        "dir": "ltr",
        "og_locale": "ru_RU",
        "ui": {
            "home_title_plain": "Лаборатория, которая читает продукты начиная с состава",
            "home_title_html": 'Читаем продукты начиная<br><span class="accent">с состава</span>',
            "home_sub": "Проверяем по открытым источникам то, о чём не рассказывает официальная страница: состав, формулу, технологию, доказательства и предостережения. На 10 языках: корейский, турецкий, болгарский, русский, немецкий, арабский, тайский, персидский, киргизский и английский.",
            "hero_note": "Это не официальный сайт Atomy, а независимый разбор. Информация не предназначена для диагностики, лечения или профилактики заболеваний и не гарантирует личный результат или доход.",
            "principles_title": "Пять слоёв, которые мы смотрим",
            "principles": [
                ["Состав", "Что внутри — названия сырья, количества в пересчёте на суточную дозу, вспомогательные и добавленные вещества."],
                ["Формула", "Как это собрано — пропорции, сочетания компонентов, решения для усвоения и стабильности."],
                ["Технология", "Какой процесс пройден — объясняем только по опубликованным производителем данным о процессе, патентам и испытаниям; неопубликованное оставляем как «не подтверждено»."],
                ["Доказательства", "На что опирается — ссылаемся на открытые исследования и документы регуляторов, разделяя исследования сырья и готового продукта."],
                ["Внимание", "Кому нужно быть осторожным — аллергии, принимаемые лекарства, беременность и кормление, период до и после операции: эти условия идут первыми."],
            ],
            "latest": "Разборы",
            "all_posts": "Все статьи",
            "read": "Читать",
            "min_read": "{n} мин чтения",
            "prev": "Предыдущая статья",
            "next": "Следующая статья",
            "back_all": "Ко всем статьям",
            "posts_count": "{n} статей",
            "filter_label": "Категория",
            "filter_empty": "В этой категории пока нет статей. Новый разбор появится здесь автоматически.",
            "about": "О лаборатории",
            "cta_about": "О лаборатории",
            "cta_post": "Прочитать критерии",
            "footer_note": "Состав · Формула · Технология · Доказательства · Внимание — читаем продукты по открытым источникам.",
            "disclaimer": "FABL Product Lab не является официальным сайтом Atomy. Статьи — справочная информация из открытых источников, а не медицинская информация и не гарантия дохода.",
            "coming_tag": "Скоро",
            "coming_title": "Разборы на этом языке готовятся",
            "coming_body": "Скоро здесь появятся разборы продуктов и на этом языке. Страница заполнится автоматически, когда статья будет добавлена.",
            "coming_back": "На корейскую главную",
            "home": "Главная",
        },
    },
    {
        "code": "de",
        "label": "Deutsch",
        "html_lang": "de",
        "dir": "ltr",
        "og_locale": "de_DE",
        "ui": {
            "home_title_plain": "Ein Labor, das Produkte von den Inhaltsstoffen her liest",
            "home_title_html": 'Produkte von den Inhaltsstoffen<br><span class="accent">her gelesen</span>',
            "home_sub": "Wir prüfen anhand öffentlicher Quellen, was die offizielle Produktseite nicht erzählt: Rezeptur, Technologie, Belege und Hinweise. In 10 Sprachen: Koreanisch, Türkisch, Bulgarisch, Russisch, Deutsch, Arabisch, Thailändisch, Persisch, Kirgisisch und Englisch.",
            "hero_note": "Dies ist keine offizielle Atomy-Seite, sondern eine unabhängige Analyse. Die Inhalte dienen nicht der Diagnose, Behandlung oder Vorbeugung von Krankheiten und versprechen weder persönliche Ergebnisse noch Einkommen.",
            "principles_title": "Fünf Ebenen, die wir betrachten",
            "principles": [
                ["Inhaltsstoffe", "Was enthalten ist — deklarierte Rohstoffnamen, Mengen bezogen auf die Tagesdosis, Träger- und Zusatzstoffe."],
                ["Rezeptur", "Wie es zusammengesetzt ist — Mengenverhältnisse, Kombination der Rohstoffe, Auslegung für Aufnahme und Stabilität."],
                ["Technologie", "Welches Verfahren durchlaufen wurde — nur anhand veröffentlichter Verfahren, Patente und Prüfungen des Herstellers; Nichtveröffentlichtes bleibt „nicht bestätigt“."],
                ["Belege", "Worauf es sich stützt — öffentliche Studien und Behördenveröffentlichungen, wobei wir Rohstoff- und Fertigproduktstudien trennen."],
                ["Hinweise", "Wer aufpassen sollte — Allergien, eingenommene Medikamente, Schwangerschaft und Stillzeit, Zeit um eine Operation: diese Bedingungen stehen vorn."],
            ],
            "latest": "Analysen",
            "all_posts": "Alle Beiträge",
            "read": "Lesen",
            "min_read": "{n} Min. Lesezeit",
            "prev": "Älterer Beitrag",
            "next": "Neuerer Beitrag",
            "back_all": "Zurück zu allen Beiträgen",
            "posts_count": "{n} Beiträge",
            "filter_label": "Kategorie",
            "filter_empty": "In dieser Kategorie gibt es noch keine Beiträge. Neue Analysen erscheinen hier automatisch.",
            "about": "Über das Labor",
            "cta_about": "Über das Labor",
            "cta_post": "Kriterien lesen",
            "footer_note": "Inhaltsstoffe · Rezeptur · Technologie · Belege · Hinweise — Produkte aus öffentlichen Quellen gelesen.",
            "disclaimer": "FABL Product Lab ist keine offizielle Atomy-Seite. Die Beiträge sind Referenzinformationen aus öffentlichen Quellen – keine medizinische Information und keine Einkommenszusage.",
            "coming_tag": "Bald",
            "coming_title": "Analysen in dieser Sprache sind in Arbeit",
            "coming_body": "Bald erscheinen auch in dieser Sprache Produktanalysen. Sobald ein Beitrag hinzukommt, füllt sich diese Seite automatisch.",
            "coming_back": "Zur koreanischen Startseite",
            "home": "Startseite",
        },
    },
    {
        "code": "ar",
        "label": "العربية",
        "html_lang": "ar",
        "dir": "rtl",
        "og_locale": "ar_AR",
        "ui": {
            "home_title_plain": "مختبر يقرأ المنتجات بدءًا من المكوّنات",
            "home_title_html": 'نقرأ المنتجات بدءًا من<br><span class="accent">المكوّنات</span>',
            "home_sub": "نتحقّق من المصادر المعلنة مما لا تذكره صفحة المنتج الرسمية: التركيبة والتقنية والأدلة والتحذيرات. بعشر لغات: الكورية والتركية والبلغارية والروسية والألمانية والعربية والتايلاندية والفارسية والقرغيزية والإنجليزية.",
            "hero_note": "هذا موقع تحليل مستقل وليس الموقع الرسمي لـ Atomy. المعلومات ليست لتشخيص الأمراض أو علاجها أو الوقاية منها، ولا تضمن نتيجة شخصية أو دخلًا.",
            "principles_title": "خمس طبقات ننظر إليها",
            "principles": [
                ["المكوّنات", "ما الذي يوجد داخله — أسماء المواد كما هي معلنة، والكميات بحسب الجرعة اليومية، والمواد الحاملة والمضافة."],
                ["التركيبة", "كيف جُمعت — نسب الكميات، واجتماع المواد معًا، والتصميم من أجل الامتصاص والثبات."],
                ["التقنية", "أي عملية جرى المرور بها — نفسّر فقط بما تنشره الشركة من عمليات وبراءات واختبارات، ونترك غير المنشور بوصفه «غير مؤكد»."],
                ["الأدلة", "على ماذا تستند — نستشهد بدراسات منشورة وإصدارات الجهات التنظيمية، ونفرّق بين دراسة المكوّن ودراسة المنتج النهائي."],
                ["التحذيرات", "من عليه الحذر — الحساسية والأدوية المستخدمة والحمل والرضاعة وفترة ما قبل الجراحة: الشروط التي يجب التحقق منها تُذكر أولًا."],
            ],
            "latest": "تحليلات",
            "all_posts": "جميع المقالات",
            "read": "اقرأ",
            "min_read": "{n} دقائق قراءة",
            "prev": "المقال السابق",
            "next": "المقال التالي",
            "back_all": "العودة إلى جميع المقالات",
            "posts_count": "{n} مقالات",
            "filter_label": "الفئة",
            "filter_empty": "لا توجد مقالات في هذه الفئة بعد. سيظهر التحليل الجديد هنا تلقائيًا.",
            "about": "عن المختبر",
            "cta_about": "عن المختبر",
            "cta_post": "اقرأ معايير التحليل",
            "footer_note": "المكوّنات · التركيبة · التقنية · الأدلة · التحذيرات — نقرأ المنتجات من المصادر المعلنة.",
            "disclaimer": "FABL Product Lab ليس الموقع الرسمي لـ Atomy. المقالات معلومات مرجعية مجمّعة من مصادر معلنة، وليست معلومات طبية ولا ضمانًا للدخل.",
            "coming_tag": "قريبًا",
            "coming_title": "تحليلات هذه اللغة قيد الإعداد",
            "coming_body": "ستنشر قريبًا تحليلات المنتجات بهذه اللغة أيضًا. وحين تُضاف مقالة تمتلئ هذه الصفحة تلقائيًا.",
            "coming_back": "إلى الصفحة الكورية",
            "home": "الرئيسية",
        },
    },
    {
        "code": "th",
        "label": "ไทย",
        "html_lang": "th",
        "dir": "ltr",
        "og_locale": "th_TH",
        "ui": {
            "home_title_plain": "ห้องแล็บที่อ่านผลิตภัณฑ์เริ่มจากส่วนผสม",
            "home_title_html": 'อ่านผลิตภัณฑ์เริ่มจาก<br><span class="accent">ส่วนผสม</span>',
            "home_sub": "เราตรวจสอบจากแหล่งข้อมูลที่เปิดเผย ในสิ่งที่หน้ารายละเอียดอย่างเป็นทางการไม่ได้บอก ทั้งสูตร ส่วนผสม เทคโนโลยี หลักฐาน และข้อควรระวัง เผยแพร่ 10 ภาษา: เกาหลี ตุรกี บัลแกเรีย รัสเซีย เยอรมัน อาหรับ ไทย เปอร์เซีย คีร์กีซ และอังกฤษ",
            "hero_note": "ที่นี่ไม่ใช่เว็บไซต์ทางการของ Atomy แต่เป็นการวิเคราะห์อิสระ ข้อมูลนี้ไม่ใช่คำแนะนำเพื่อวินิจฉัย รักษา หรือป้องกันโรค และไม่รับประกันผลลัพธ์ส่วนบุคคลหรือรายได้",
            "principles_title": "ห้าชั้นที่เราดู",
            "principles": [
                ["ส่วนผสม", "มีอะไรอยู่ข้างใน — ชื่อวัตถุดิบตามที่ระบุ ปริมาณเทียบต่อการบริโภคต่อวัน รวมถึงสารช่วยและสารเติมแต่ง"],
                ["สูตร", "ประกอบกันอย่างไร — สัดส่วนของปริมาณ การใช้ร่วมกับวัตถุดิบอื่น การออกแบบเพื่อการดูดซึมและความคงตัว"],
                ["เทคโนโลยี", "ผ่านกระบวนการใดมา — อธิบายจากข้อมูลกระบวนการ สิทธิบัตร และผลทดสอบที่ผู้ผลิตเปิดเผยเท่านั้น ส่วนที่ไม่เปิดเผยจะระบุว่า 'ยังยืนยันไม่ได้'"],
                ["หลักฐาน", "อ้างอิงจากอะไร — อ้างงานวิจัยที่เปิดเผยและประกาศของหน่วยงานกำกับดูแล โดยแยกงานวิจัยวัตถุดิบออกจากงานวิจัยผลิตภัณฑ์สำเร็จรูป"],
                ["ข้อควรระวัง", "ใครต้องระวัง — ภูมิแพ้ ยาที่ใช้อยู่ ตั้งครรภ์และให้นมบุตร ช่วงก่อนและหลังผ่าตัด: เงื่อนไขที่ต้องตรวจสอบจะเขียนไว้ก่อน"],
            ],
            "latest": "บทวิเคราะห์",
            "all_posts": "บทความทั้งหมด",
            "read": "อ่าน",
            "min_read": "อ่าน {n} นาที",
            "prev": "บทความก่อนหน้า",
            "next": "บทความถัดไป",
            "back_all": "กลับไปที่บทความทั้งหมด",
            "posts_count": "{n} บทความ",
            "filter_label": "หมวดหมู่",
            "filter_empty": "ยังไม่มีบทความในหมวดนี้ เมื่อมีบทวิเคราะห์ใหม่จะแสดงที่นี่โดยอัตโนมัติ",
            "about": "เกี่ยวกับห้องแล็บ",
            "cta_about": "เกี่ยวกับห้องแล็บ",
            "cta_post": "อ่านเกณฑ์การวิเคราะห์",
            "footer_note": "ส่วนผสม · สูตร · เทคโนโลยี · หลักฐาน · ข้อควรระวัง — อ่านผลิตภัณฑ์จากแหล่งข้อมูลที่เปิดเผย",
            "disclaimer": "FABL Product Lab ไม่ใช่เว็บไซต์ทางการของ Atomy บทความเป็นการรวบรวมข้อมูลอ้างอิงจากแหล่งที่เปิดเผย ไม่ใช่ข้อมูลทางการแพทย์และไม่ใช่การรับประกันรายได้",
            "coming_tag": "เร็วๆ นี้",
            "coming_title": "บทวิเคราะห์ภาษาไทยกำลังจัดทำ",
            "coming_body": "เร็วๆ นี้จะมีบทวิเคราะห์ผลิตภัณฑ์ภาษาไทยที่นี่ เมื่อเพิ่มบทความแล้วหน้านี้จะเติมให้อัตโนมัติ",
            "coming_back": "ไปที่หน้าภาษาเกาหลี",
            "home": "หน้าแรก",
        },
    },
    {
        "code": "fa",
        "label": "فارسی",
        "html_lang": "fa",
        "dir": "rtl",
        "og_locale": "fa_IR",
        "ui": {
            "home_title_plain": "آزمایشگاهی که محصول را از ترکیبات می‌خواند",
            "home_title_html": 'محصول را از ترکیبات<br><span class="accent">می‌خوانیم</span>',
            "home_sub": "آنچه صفحهٔ رسمی محصول نمی‌گوید را از منابع عمومی بررسی می‌کنیم: ترکیب، فناوری، شواهد و هشدارها. به ۱۰ زبان: کره‌ای، ترکی، بلغاری، روسی، آلمانی، عربی، تایلندی، فارسی، قرقیزی و انگلیسی.",
            "hero_note": "این سایت رسمی Atomy نیست و یک تحلیل مستقل است. اطلاعات آن برای تشخیص، درمان یا پیشگیری بیماری نیست و نتیجهٔ فردی یا درآمد را تضمین نمی‌کند.",
            "principles_title": "پنج لایه‌ای که می‌بینیم",
            "principles": [
                ["ترکیبات", "چه چیزی در آن است — نام مواد به همان صورت درج‌شده، مقدار بر پایهٔ مصرف روزانه و مواد کمکی و افزودنی."],
                ["ترکیب", "چگونه کنار هم گذاشته شده — نسبت مقدارها، همراهی مواد با یکدیگر و طراحی برای جذب و پایداری."],
                ["فناوری", "از چه فرایندی گذشته — فقط بر پایهٔ فرایند، حق اختراع و آزمون‌های منتشرشدهٔ سازنده توضیح می‌دهیم و بخش منتشرنشده را «تأییدنشده» می‌گذاریم."],
                ["شواهد", "بر چه چیزی تکیه دارد — به پژوهش‌های عمومی و اطلاعیه‌های نهادهای نظارتی ارجاع می‌دهیم و پژوهش مادهٔ اولیه را از پژوهش محصول نهایی جدا می‌کنیم."],
                ["هشدار", "چه کسی باید احتیاط کند — حساسیت، داروهای مصرفی، بارداری و شیردهی، پیش و پس از جراحی: شرایطی که باید نخست بررسی شود، اول نوشته می‌شود."],
            ],
            "latest": "تحلیل‌ها",
            "all_posts": "همهٔ مطالب",
            "read": "بخوانید",
            "min_read": "مطالعهٔ {n} دقیقه",
            "prev": "مطلب قبلی",
            "next": "مطلب بعدی",
            "back_all": "بازگشت به همهٔ مطالب",
            "posts_count": "{n} مطلب",
            "filter_label": "دسته",
            "filter_empty": "در این دسته هنوز مطلبی نیست. تحلیل تازه به‌طور خودکار اینجا نمایش داده می‌شود.",
            "about": "دربارهٔ آزمایشگاه",
            "cta_about": "دربارهٔ آزمایشگاه",
            "cta_post": "معیارهای تحلیل را بخوانید",
            "footer_note": "ترکیبات · ترکیب · فناوری · شواهد · هشدار — محصول را از منابع عمومی می‌خوانیم.",
            "disclaimer": "FABL Product Lab سایت رسمی Atomy نیست. مطالب، اطلاعات مرجعی از منابع عمومی است؛ نه اطلاعات پزشکی و نه تضمین درآمد.",
            "coming_tag": "به‌زودی",
            "coming_title": "تحلیل‌های فارسی در حال آماده‌سازی است",
            "coming_body": "به‌زودی تحلیل محصول به فارسی هم منتشر می‌شود. با افزوده شدن مطلب، این صفحه خودکار پر می‌شود.",
            "coming_back": "رفتن به صفحهٔ کره‌ای",
            "home": "صفحهٔ اصلی",
        },
    },
    {
        "code": "ky",
        "label": "Кыргызча",
        "html_lang": "ky",
        "dir": "ltr",
        "og_locale": "ky_KG",
        "ui": {
            "home_title_plain": "Продуктуну курамынан баштап терең окуган лаборатория",
            "home_title_html": 'Продуктуну курамынан баштап<br><span class="accent">терең окуйбуз</span>',
            "home_sub": "Расмий баракча айтпаган курам, технология, далилдер жана эскертүүлөрдү ачык булактардан текшеребиз. 10 тилде: корей, түрк, болгар, орус, немис, араб, тай, фарсы, кыргыз жана англис.",
            "hero_note": "Бул Atomy'нин расмий сайты эмес, көз карандысыз талдоо. Маалымат ооруну аныктоо, дарылоо же алдын алуу үчүн эмес, жеке натыйжага же кирешеге кепилдик бербейт.",
            "principles_title": "Биз караган беш катмар",
            "principles": [
                ["Курамы", "Эмне бар — жазылган чийки заттардын аталышы, күнүмдүк кабылдоого карата өлчөмү, көмөкчү жана кошулма заттар."],
                ["Айкалышы", "Кантип бириктирилген — өлчөмдөрдүн катышы, заттардын айкалышы, сиңирүү жана туруктуулук үчүн долбоор."],
                ["Технология", "Кандай процесстен өткөн — өндүрүүчү жарыялаган процесс, патент жана сыноо маалыматтарынын негизинде гана түшүндүрөбүз; жарыяланбаганын «тастыкталган эмес» деп калтырабыз."],
                ["Далилдер", "Эмнеге таянат — ачык изилдөөлөргө жана көзөмөл органдарынын жарыяларына шилтеме кылабыз, чийки зат изилдөөсүн даяр продукт изилдөөсүнөн ажыратабыз."],
                ["Эскертүү", "Ким этият болушу керек — аллергия, ичип жүргөн дары, кош бойлуулук жана эмчек эмизүү, операцияга чейинки жана кийинки мезгил: текшерүүгө тийиштүү шарттар алдыга жазылат."],
            ],
            "latest": "Талдоолор",
            "all_posts": "Бардык макалалар",
            "read": "Окуу",
            "min_read": "{n} мүн окуу",
            "prev": "Мурунку макала",
            "next": "Кийинки макала",
            "back_all": "Бардык макалаларга кайтуу",
            "posts_count": "{n} макала",
            "filter_label": "Категория",
            "filter_empty": "Бул категорияда азырынча макала жок. Жаңы талдоо кошулганда бул жерде өзү көрүнөт.",
            "about": "Лаборатория тууралуу",
            "cta_about": "Лаборатория тууралуу",
            "cta_post": "Талдоо критерийлерин окуу",
            "footer_note": "Курам · Айкалыш · Технология · Далилдер · Эскертүү — продуктуну ачык булактардан окуйбуз.",
            "disclaimer": "FABL Product Lab — Atomy'нин расмий сайты эмес. Макалалар ачык булактардан алынган маалымдама маалымат, медициналык маалымат да, киреше кепилдиги да эмес.",
            "coming_tag": "Жакында",
            "coming_title": "Бул тилдеги талдоолор даярдалууда",
            "coming_body": "Жакында бул тилде да продукт талдоолору чыгат. Макала кошулганда бул барак өзү толукталат.",
            "coming_back": "Корей баракчасына өтүү",
            "home": "Башкы бет",
        },
    },
    {
        "code": "en",
        "label": "English",
        "html_lang": "en",
        "dir": "ltr",
        "og_locale": "en_US",
        "ui": {
            "home_title_plain": "A lab that reads products from the ingredients up",
            "home_title_html": 'Reading products from the<br><span class="accent">ingredients up</span>',
            "home_sub": "We check public sources for what the official product page doesn't tell you — formulation, technology, evidence and cautions. In 10 languages: Korean, Turkish, Bulgarian, Russian, German, Arabic, Thai, Persian, Kyrgyz and English.",
            "hero_note": "This is an independent analysis site, not Atomy's official site. It is not information for diagnosing, treating or preventing disease, and does not guarantee individual results or income.",
            "principles_title": "The five layers we look at",
            "principles": [
                ["Ingredients", "What is inside — the declared ingredient names, amounts per daily intake, excipients and additives."],
                ["Formulation", "How it is put together — the ratios of amounts, the combination of ingredients used together, the design for absorption and stability."],
                ["Technology", "What process it went through — explained only on the basis of published processes, patents and test data; what isn't published stays 'not confirmable'."],
                ["Evidence", "What backs it up — we cite public research and regulator notices, and separate ingredient studies from finished-product studies."],
                ["Cautions", "Who should be careful — conditions to check first, such as allergies, medications, pregnancy and breastfeeding, and around surgery."],
            ],
            "latest": "Analyses",
            "all_posts": "All articles",
            "read": "Read",
            "min_read": "{n} min read",
            "prev": "Previous article",
            "next": "Next article",
            "back_all": "Back to all articles",
            "posts_count": "{n} articles",
            "filter_label": "Category",
            "filter_empty": "There are no articles in this category yet. A new analysis will appear here automatically.",
            "about": "About the lab",
            "cta_about": "About the lab",
            "cta_post": "Read our criteria",
            "footer_note": "Ingredient · Formulation · Technology · Evidence · Cautions — reading products from public sources.",
            "disclaimer": "FABL Product Lab is not the official Atomy site. The articles are reference information compiled from public sources — not medical information and not an income guarantee.",
            "coming_tag": "Coming soon",
            "coming_title": "Analyses in this language are in preparation",
            "coming_body": "Product analyses will appear in this language soon. This page fills in automatically when an article is added.",
            "coming_back": "Go to the Korean home",
            "home": "Home",
        },
    },
]
LANG_BY_CODE = {cfg["code"]: cfg for cfg in LANGS}

ABOUT = json.loads((CONTENT_DIR / "about.json").read_text(encoding="utf-8"))
ABOUT_SLUG = "about"

# --------------------------------------------------------------------------
# Frontmatter
# --------------------------------------------------------------------------
def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        inner = value[1:-1]
        if value[0] == '"':
            inner = inner.replace('\\"', '"').replace("\\\\", "\\")
        else:
            inner = inner.replace("''", "'")
        return inner
    return value


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """Parse a small YAML subset: key: value, key: [a, b], key: with '- item' lists."""
    text = text.replace("\r\n", "\n")
    if not text.startswith("---"):
        return {}, text
    lines = text.split("\n")
    end = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end = idx
            break
    if end is None:
        return {}, text

    meta: dict = {}
    current_key = None
    for raw in lines[1:end]:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- ") and current_key:
            meta.setdefault(current_key, [])
            if isinstance(meta[current_key], str):
                meta[current_key] = [meta[current_key]] if meta[current_key] else []
            meta[current_key].append(_unquote(stripped[2:]))
            continue
        if ":" not in raw:
            continue
        key, value = raw.split(":", 1)
        key = key.strip()
        value = value.strip()
        current_key = key
        if value == "":
            meta[key] = []
        elif value.startswith("[") and value.endswith("]"):
            inner = value[1:-1].strip()
            meta[key] = [_unquote(item) for item in inner.split(",") if item.strip()] if inner else []
        else:
            meta[key] = _unquote(value)
    return meta, "\n".join(lines[end + 1 :])


# --------------------------------------------------------------------------
# Minimal Markdown renderer + product-analysis panels
# --------------------------------------------------------------------------
IMAGE_MD_RE = re.compile(r'!\[([^\]]*)\]\(([^)\s]+)(?:\s+"([^"]*)")?\)')
LINK_MD_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
IMG_TAG_LINE_RE = re.compile(r"^\[IMG:\s*([^\]]+)\]\s*$")
IMAGE_ONLY_RE = re.compile(r'^!\[([^\]]*)\]\(([^)\s]+)(?:\s+"([^"]*)")?\)\s*$')
HR_RE = re.compile(r"^([-*_])(?:\s*\1){2,}$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
UL_RE = re.compile(r"^\s*[-*+]\s+(.*)$")
OL_RE = re.compile(r"^\s*(\d+)[.)]\s+(.*)$")
TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|?\s*$")
HASHTAGS_RE = re.compile(r"^(#[^\s#]+)(\s+#[^\s#]+)*$")
PANEL_OPEN_RE = re.compile(r"^:::([a-z][a-z0-9-]*)(?:\s+(.+?))?\s*$")
PANEL_END = ":::"
COMPARE_SEP_RE = re.compile(r"^\s*===\s*$", re.M)
PANEL_TYPES = {"spec", "pros", "cons", "caution", "compare", "sources", "note", "quote"}


class ImageNotFound(FileNotFoundError):
    pass


def resolve_img(src: str, ctx: dict) -> str:
    src = html.unescape(src.strip())
    if re.match(r"^(https?:)?//", src) or src.startswith("/") or src.startswith("data:"):
        return src
    src = src.lstrip("./")
    slug = ctx["slug"]
    if src.startswith("assets/"):
        candidate = ROOT / src
        rel = src
    else:
        name = src.split("/")[-1]
        candidate = ASSETS_DIR / slug / name
        rel = f"assets/{slug}/{name}"
    if not candidate.exists():
        alt = ASSETS_DIR / slug / f"{Path(src).stem}.webp"
        if not src.startswith("assets/") and alt.exists():
            candidate = alt
            rel = f"assets/{slug}/{alt.name}"
        else:
            raise ImageNotFound(f"Image not found: {candidate} (post: {slug})")
    return f"{ctx['root']}/{rel}"


def _stash(tokens: list, fragment: str) -> str:
    tokens.append(fragment)
    return f"\x00{len(tokens) - 1}\x00"


def render_inline(text: str, ctx: dict) -> str:
    tokens: list[str] = []
    s = html.escape(text, quote=False)

    s = re.sub(r"`([^`\n]+)`", lambda m: _stash(tokens, f"<code>{m.group(1)}</code>"), s)

    def _img(m: re.Match) -> str:
        alt, src, title = m.group(1), m.group(2), m.group(3)
        t = f' title="{html.escape(title)}"' if title else ""
        return _stash(
            tokens,
            f'<img src="{html.escape(resolve_img(src, ctx), quote=True)}" '
            f'alt="{html.escape(alt)}" loading="lazy"{t}>',
        )

    s = IMAGE_MD_RE.sub(_img, s)

    def _link(m: re.Match) -> str:
        href = html.escape(m.group(2), quote=True)
        return _stash(
            tokens,
            f'<a href="{href}" target="_blank" rel="noopener noreferrer">{m.group(1)}</a>',
        )

    s = LINK_MD_RE.sub(_link, s)

    def _url(m: re.Match) -> str:
        raw = m.group(0)
        trail = ""
        while raw and raw[-1] in ".,;:!?)":
            trail = raw[-1] + trail
            raw = raw[:-1]
        if not raw:
            return m.group(0)
        href = html.escape(raw, quote=True)
        return _stash(
            tokens,
            f'<a href="{href}" target="_blank" rel="noopener noreferrer">{raw}</a>',
        ) + trail

    s = re.sub(r'https?://[^\s<>"\x00]+', _url, s)

    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\*\w])\*([^\*\n]+)\*(?!\*)", r"<em>\1</em>", s)

    for i, fragment in enumerate(tokens):
        s = s.replace(f"\x00{i}\x00", fragment)
    return s


def _is_block_start(lines: list[str], i: int) -> bool:
    stripped = lines[i].strip()
    if not stripped:
        return True
    if stripped.startswith("```"):
        return True
    if PANEL_OPEN_RE.match(stripped):
        return True
    if re.match(r"^#{1,6}\s", stripped):
        return True
    if HR_RE.match(stripped):
        return True
    if COMPARE_SEP_RE.match(stripped):
        return True
    if IMG_TAG_LINE_RE.match(stripped) or IMAGE_ONLY_RE.match(stripped):
        return True
    if stripped.startswith(">"):
        return True
    if UL_RE.match(lines[i]) or OL_RE.match(lines[i]):
        return True
    if "|" in stripped and i + 1 < len(lines) and TABLE_SEP_RE.match(lines[i + 1]):
        return True
    return False


def _split_row(line: str) -> list[str]:
    row = line.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|"):
        row = row[:-1]
    return [cell.strip() for cell in row.split("|")]


def _parse_table(lines: list[str], i: int, ctx: dict) -> tuple[str, int]:
    header = _split_row(lines[i])
    seps = _split_row(lines[i + 1])
    aligns = []
    for sep in seps:
        sep = sep.strip()
        if sep.startswith(":") and sep.endswith(":"):
            aligns.append("center")
        elif sep.endswith(":"):
            aligns.append("right")
        else:
            aligns.append("left")
    i += 2
    body_rows = []
    while i < len(lines) and lines[i].strip() and "|" in lines[i]:
        body_rows.append(_split_row(lines[i]))
        i += 1

    def _align(idx: int) -> str:
        a = aligns[idx] if idx < len(aligns) else "left"
        return "" if a == "left" else f' style="text-align:{a}"'

    out = ['<div class="table-wrap"><table>', "<thead><tr>"]
    for idx, cell in enumerate(header):
        out.append(f"<th{_align(idx)}>{render_inline(cell, ctx)}</th>")
    out.append("</tr></thead>")
    if body_rows:
        out.append("<tbody>")
        for row in body_rows:
            out.append("<tr>")
            for idx in range(len(header)):
                cell = row[idx] if idx < len(row) else ""
                out.append(f"<td{_align(idx)}>{render_inline(cell, ctx)}</td>")
            out.append("</tr>")
        out.append("</tbody>")
    out.append("</table></div>")
    return "".join(out), i


def _parse_list(lines: list[str], i: int, ctx: dict) -> tuple[str, int]:
    ordered = bool(OL_RE.match(lines[i])) and not UL_RE.match(lines[i])
    items: list[list[str]] = []
    n = len(lines)
    while i < n:
        line = lines[i]
        m = OL_RE.match(line) if ordered else UL_RE.match(line)
        if m:
            items.append([m.group(m.lastindex) if ordered else m.group(1)])
            i += 1
            continue
        if not line.strip():
            if i + 1 < n and ((OL_RE.match(lines[i + 1]) if ordered else UL_RE.match(lines[i + 1]))):
                i += 1
                continue
            break
        if items and (line.startswith("  ") or line.startswith("\t")):
            items[-1].append(line.strip())
            i += 1
            continue
        break

    tag = "ol" if ordered else "ul"
    out = [f"<{tag}>"]
    for item in items:
        out.append(f"<li>{render_inline(' '.join(item), ctx)}</li>")
    out.append(f"</{tag}>")
    return "".join(out), i


PANEL_KICKER = {
    "spec": "SPEC",
    "pros": "＋",
    "cons": "−",
    "caution": "!",
    "compare": "A / B",
    "sources": "REF",
    "note": "i",
    "quote": "“",
}


def render_panel(ptype: str, title: str, inner_md: str, ctx: dict) -> str:
    kicker = PANEL_KICKER.get(ptype, "")
    label = ""
    if title:
        label = (
            '<p class="panel-title">'
            f'<span class="panel-kicker" aria-hidden="true">{html.escape(kicker)}</span>'
            f"<span>{render_inline(title, ctx)}</span></p>"
        )
    if ptype == "compare":
        parts = COMPARE_SEP_RE.split(inner_md)
        cols = []
        for part in parts[:2]:
            body = render_markdown(part, ctx) if part.strip() else ""
            cols.append(f'<div class="cmp-col">{body}</div>')
        return (
            f'<div class="panel panel-compare">{label}'
            f'<div class="cmp-grid">{"".join(cols)}</div></div>'
        )
    body = render_markdown(inner_md, ctx)
    return f'<div class="panel panel-{ptype}">{label}<div class="panel-body">{body}</div></div>'


def render_markdown(md: str, ctx: dict) -> str:
    lines = md.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        raw = lines[i]
        stripped = raw.strip()
        if not stripped:
            i += 1
            continue

        # product-analysis panel
        m = PANEL_OPEN_RE.match(stripped)
        if m and m.group(1) in PANEL_TYPES:
            ptype = m.group(1)
            ptitle = (m.group(2) or "").strip()
            i += 1
            buf = []
            while i < n and lines[i].strip() != PANEL_END:
                buf.append(lines[i])
                i += 1
            i += 1  # consume closing :::
            out.append(render_panel(ptype, ptitle, "\n".join(buf), ctx))
            continue

        if stripped.startswith("```"):
            i += 1
            buf = []
            while i < n and not lines[i].strip().startswith("```"):
                buf.append(lines[i])
                i += 1
            i += 1
            out.append(f"<pre><code>{html.escape(chr(10).join(buf))}</code></pre>")
            continue

        if HR_RE.match(stripped):
            out.append("<hr>")
            i += 1
            continue

        m = HEADING_RE.match(stripped)
        if m:
            level = len(m.group(1))
            out.append(f"<h{level}>{render_inline(m.group(2), ctx)}</h{level}>")
            i += 1
            continue

        m = IMG_TAG_LINE_RE.match(stripped)
        if m:
            src = resolve_img(m.group(1).strip(), ctx)
            out.append(f'<figure><img src="{html.escape(src, quote=True)}" alt="" loading="lazy"></figure>')
            i += 1
            continue

        m = IMAGE_ONLY_RE.match(stripped)
        if m:
            alt, src, title = m.group(1), m.group(2), m.group(3)
            t = f' title="{html.escape(title)}"' if title else ""
            resolved = resolve_img(src, ctx)
            out.append(
                f'<figure><img src="{html.escape(resolved, quote=True)}" '
                f'alt="{html.escape(alt)}" loading="lazy"{t}></figure>'
            )
            i += 1
            continue

        if stripped.startswith(">"):
            buf = []
            while i < n and lines[i].strip().startswith(">"):
                buf.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            inner = render_markdown("\n".join(buf), ctx)
            out.append(f"<blockquote>{inner}</blockquote>")
            continue

        if "|" in stripped and i + 1 < n and TABLE_SEP_RE.match(lines[i + 1]):
            table_html, i = _parse_table(lines, i, ctx)
            out.append(table_html)
            continue

        if UL_RE.match(raw) or OL_RE.match(raw):
            list_html, i = _parse_list(lines, i, ctx)
            out.append(list_html)
            continue

        buf = [stripped]
        i += 1
        while i < n and lines[i].strip() and not _is_block_start(lines, i):
            buf.append(lines[i].strip())
            i += 1
        para = " ".join(buf)

        if para.startswith("🏷"):
            out.append(f'<p class="tag-label">{html.escape(para)}</p>')
            continue
        if HASHTAGS_RE.match(para):
            chips = "".join(f'<span class="tag">{html.escape(tok)}</span>' for tok in para.split())
            out.append(f'<p class="hashtags">{chips}</p>')
            continue
        out.append(f"<p>{render_inline(para, ctx)}</p>")

    return "\n".join(out)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
MONTHS = {
    "tr": ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"],
    "bg": ["януари", "февруари", "март", "април", "май", "юни", "юли", "август", "септември", "октомври", "ноември", "декември"],
    "ru": ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"],
    "de": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"],
    "ar": ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"],
    "th": ["มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน", "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"],
    "fa": ["ژانویه", "فوریه", "مارس", "آوریل", "مه", "ژوئن", "ژوئیه", "اوت", "سپتامبر", "اکتبر", "نوامبر", "دسامبر"],
    "ky": ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"],
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
}


def format_date(date_str: str, lang: str, long: bool = False) -> str:
    try:
        y, m, d = (int(x) for x in date_str.split("-"))
    except ValueError:
        return date_str
    if lang == "ko":
        return f"{y}년 {m}월 {d}일" if long else f"{y}. {m}. {d}."
    if lang == "en":
        name = MONTHS["en"][m - 1]
        return f"{name} {d}, {y}" if long else f"{name[:3]} {d}, {y}"
    if lang == "th":
        by = y + 543
        if long:
            return f"{d} {MONTHS['th'][m - 1]} {by}"
        return f"{d:02d}/{m:02d}/{by}"
    if lang in ("ar", "fa"):
        if long:
            return f"{d} {MONTHS[lang][m - 1]} {y}"
        return f"{d:02d}/{m:02d}/{y}"
    if long and lang in MONTHS:
        name = MONTHS[lang][m - 1]
        if lang == "bg":
            return f"{d} {name} {y} г."
        if lang == "ru":
            return f"{d} {name} {y} г."
        if lang == "ky":
            return f"{d} {name} {y}-ж."
        if lang == "de":
            return f"{d}. {name} {y}"
        return f"{d} {name} {y}"
    return f"{d:02d}.{m:02d}.{y}"


def compute_reading_minutes(body: str, lang: str = "ko") -> int:
    text = re.sub(r"```.*?```", "", body, flags=re.S)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[IMG:[^\]]*\]", "", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[#>*`|\-\[\]()=:]", " ", text)
    chars = len(re.sub(r"\s+", "", text))
    cpm = CHARS_PER_MINUTE_BY_LANG.get(lang, 500)
    return max(1, int(round(chars / cpm)))


def strip_first_h1(body: str) -> str:
    lines = body.lstrip("\n").split("\n")
    for idx, line in enumerate(lines):
        if not line.strip():
            continue
        if re.match(r"^#\s+", line):
            return "\n".join(lines[idx + 1 :]).lstrip("\n")
        break
    return body


def render_hreflang_alternates(base_url: str, posts_by_lang: dict, slug: str | None = None) -> str:
    links = []
    for cfg in LANGS:
        code = cfg["code"]
        if slug is not None:
            if slug != ABOUT_SLUG and not any(p["slug"] == slug for p in posts_by_lang.get(code, [])):
                continue
            href = f"{base_url}/{code}/{slug}/"
        else:
            href = f"{base_url}/{code}/"
        links.append(f'<link rel="alternate" hreflang="{code}" href="{html.escape(href, quote=True)}">')
    if slug is not None:
        x_default = f"{base_url}/{DEFAULT_LANG}/{slug}/"
    else:
        x_default = f"{base_url}/"
    links.append(f'<link rel="alternate" hreflang="x-default" href="{html.escape(x_default, quote=True)}">')
    return "\n".join(links) + "\n"


IMG_EXTS = (".webp", ".png", ".jpg", ".jpeg")
LOCALIZED_DIAGRAM_RE = re.compile(r"^diagram-[a-z]{2}\.", re.IGNORECASE)


def pick_thumbnail(slug: str, lang: str) -> str | None:
    """Pick the thumbnail for *slug* in *lang*.

    Order:
      1. the language's own diagram (ko: diagram-ko.webp if present, else diagram.webp;
         others: diagram-{lang}.webp)
      2. a non-localized image (img-1.*, cover.*, diagram.webp) — never another
         language's diagram-{other}.webp
      3. last resort: any image in the folder
    """
    folder = ASSETS_DIR / slug
    if not folder.is_dir():
        return None

    def hit(names: list[str]) -> str | None:
        for name in names:
            if (folder / name).exists():
                return f"assets/{slug}/{name}"
        return None

    # 1) language-matched diagram
    if lang == "ko":
        found = hit([f"diagram-ko{ext}" for ext in IMG_EXTS] + [f"diagram{ext}" for ext in IMG_EXTS])
    else:
        found = hit([f"diagram-{lang}{ext}" for ext in IMG_EXTS])
    if found:
        return found

    # 2) non-localized images
    fallback_names = [f"img-1{ext}" for ext in IMG_EXTS]
    fallback_names += [f"cover{ext}" for ext in IMG_EXTS]
    fallback_names += [f"diagram{ext}" for ext in IMG_EXTS]
    found = hit(fallback_names)
    if found:
        return found
    for candidate in sorted(folder.iterdir()):
        if candidate.suffix.lower() not in IMG_EXTS:
            continue
        if LOCALIZED_DIAGRAM_RE.match(candidate.name):
            continue
        return f"assets/{slug}/{candidate.name}"

    # 3) last resort
    for candidate in sorted(folder.iterdir()):
        if candidate.suffix.lower() in IMG_EXTS:
            return f"assets/{slug}/{candidate.name}"
    return None


def category_label(cat: str, lang: str) -> str:
    return CATEGORY_LABELS.get(cat, CATEGORY_LABELS["guide"]).get(lang, cat)


# --------------------------------------------------------------------------
# Content loading
# --------------------------------------------------------------------------
def load_posts() -> tuple[dict[str, list[dict]], list[str]]:
    warnings: list[str] = []
    posts_by_lang: dict[str, list[dict]] = {code: [] for code in LANGS_ALL_ORDER}
    for code in LANGS_ALL_ORDER:
        folder = CONTENT_DIR / code
        if not folder.is_dir():
            continue
        seen: set[str] = set()
        for path in sorted(folder.glob("*.md")):
            if path.name.lower() in {"readme.md", "index.md"}:
                continue
            meta, body = parse_frontmatter(path.read_text(encoding="utf-8"))
            if meta.get("lang") and meta["lang"] != code:
                warnings.append(f"{path.name}: frontmatter lang={meta['lang']} differs from folder {code}; using folder.")
            slug = str(meta.get("slug") or path.stem).strip()
            title = str(meta.get("title") or "").strip()
            if not title:
                m = re.search(r"^#\s+(.+)$", body, flags=re.M)
                title = m.group(1).strip() if m else slug
                warnings.append(f"{path.name}: missing title in frontmatter; using heading.")
            date_str = str(meta.get("date") or "").strip()
            if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
                raise SystemExit(f"{path}: frontmatter 'date' must be YYYY-MM-DD (got {date_str!r})")
            if slug in seen:
                raise SystemExit(f"Duplicate slug '{slug}' in content/{code}/")
            seen.add(slug)
            cat = str(meta.get("category") or "guide").strip()
            if cat not in CATEGORIES or cat == "all":
                warnings.append(f"{code}/{path.name}: unknown category '{cat}'; using 'guide'.")
                cat = "guide"
            tags = meta.get("tags") or []
            if isinstance(tags, str):
                tags = [t.strip() for t in tags.split(",") if t.strip()]
            tags = [str(t).lstrip("#") for t in tags]
            post = {
                "lang": code,
                "slug": slug,
                "title": title,
                "date": date_str,
                "category": cat,
                "summary": str(meta.get("summary") or "").strip(),
                "tags": tags,
                "body": body.strip() + "\n",
                "minutes": compute_reading_minutes(body, code),
                "thumb": pick_thumbnail(slug, code),
                "source": path.name,
            }
            if not post["summary"]:
                first_p = next(
                    (ln.strip() for ln in body.split("\n") if ln.strip() and not ln.strip().startswith(("#", ">", "!", "|", "-", ":"))),
                    "",
                )
                post["summary"] = re.sub(r"[*`]", "", first_p)[:160]
            posts_by_lang[code].append(post)
        posts_by_lang[code].sort(key=lambda p: (p["date"], p["slug"]), reverse=True)
    return posts_by_lang, warnings


# --------------------------------------------------------------------------
# HTML fragments
# --------------------------------------------------------------------------
def render_lang_nav(posts_by_lang: dict[str, list[dict]], current_code: str, root: str, slug: str | None = None) -> str:
    links = []
    for cfg in LANGS:
        code = cfg["code"]
        langs_posts = posts_by_lang.get(code, [])
        if slug and (slug == ABOUT_SLUG or any(p["slug"] == slug for p in langs_posts)):
            href = f"{root}/{code}/{slug}/"
        else:
            href = f"{root}/{code}/"
        classes = ["lang-link"]
        if code == current_code:
            classes.append("is-active")
        current = ' aria-current="page"' if code == current_code else ""
        links.append(
            f'<a class="{" ".join(classes)}" href="{href}" hreflang="{code}" lang="{code}"{current}>'
            f"{html.escape(cfg['label'])}</a>"
        )
    return f'<nav class="lang-nav" aria-label="Language">{"".join(links)}</nav>'


def render_header(lang_code: str, root: str, posts_by_lang: dict, slug: str | None = None) -> str:
    lang_home = f"{root}/{lang_code}/"
    ui = LANG_BY_CODE[lang_code]["ui"]
    return (
        '<header class="site-header">'
        '<div class="header-inner">'
        f'<a class="brand" href="{lang_home}" aria-label="{SITE_NAME}">'
        f'<span class="brand-mark">{BRAND_SVG}</span>'
        '<span class="brand-text">'
        f'<span class="brand-name">{SITE_NAME}</span>'
        f'<span class="brand-tag">{SITE_TAGLINE}</span>'
        "</span>"
        "</a>"
        f"{render_lang_nav(posts_by_lang, lang_code, root, slug)}"
        f'<a class="header-about" href="{lang_home}{ABOUT_SLUG}/">{html.escape(ui["about"])}</a>'
        "</div>"
        "<script>(function(){var n=document.querySelector('.lang-nav');if(!n)return;"
        "var a=n.querySelector('.lang-link.is-active');if(!a)return;"
        "var ar=a.getBoundingClientRect(),nr=n.getBoundingClientRect();"
        "if(ar.left<nr.left+4||ar.right>nr.right-4){"
        "n.scrollLeft+=(ar.left-nr.left)-(n.clientWidth-a.offsetWidth)/2;}"
        "})();</script>"
        "</header>"
    )


def render_footer(lang_code: str, root: str, posts_by_lang: dict) -> str:
    cfg = LANG_BY_CODE[lang_code]
    ui = cfg["ui"]
    links = []
    for other in LANGS:
        code = other["code"]
        current = ' aria-current="page"' if code == lang_code else ""
        links.append(
            f'<a href="{root}/{code}/" hreflang="{code}" lang="{code}"{current}>{html.escape(other["label"])}</a>'
        )
    year = _date.today().year
    return (
        '<footer class="site-footer">'
        '<div class="footer-inner">'
        '<div class="footer-top">'
        f'<div class="footer-brand">{SITE_NAME}'
        f'<span class="footer-tag">{SITE_TAGLINE}</span></div>'
        f'<nav class="footer-langs" aria-label="Language">{"".join(links)}</nav>'
        "</div>"
        f'<p class="footer-note">{html.escape(ui["footer_note"])}</p>'
        f'<p class="footer-disclaimer">{html.escape(ui["disclaimer"])}</p>'
        f'<p class="footer-about"><a href="{root}/{lang_code}/{ABOUT_SLUG}/">{html.escape(ui["about"])}</a></p>'
        f'<p class="footer-copy">© {year} {SITE_NAME}</p>'
        "</div>"
        "</footer>"
    )


def render_shell(
    *,
    lang_code: str,
    root: str,
    posts_by_lang: dict,
    current_slug: str | None,
    title: str,
    description: str,
    canonical: str,
    og_type: str,
    og_image: str | None,
    body_html: str,
    extra_head: str = "",
) -> str:
    cfg = LANG_BY_CODE[lang_code]
    esc_title = html.escape(title, quote=True)
    esc_desc = html.escape(description, quote=True)
    og_tags = ""
    if og_image:
        og_tags = (
            f'<meta property="og:image" content="{html.escape(og_image, quote=True)}">\n'
            f'<meta property="og:image:width" content="1200">\n'
            f'<meta property="og:image:height" content="630">\n'
            f'<meta name="twitter:image" content="{html.escape(og_image, quote=True)}">\n'
        )
    canonical_esc = html.escape(canonical, quote=True)
    return f"""<!doctype html>
<html lang="{cfg["html_lang"]}" dir="{cfg.get("dir", "ltr")}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title}</title>
<meta name="description" content="{esc_desc}">
<link rel="canonical" href="{canonical_esc}">
<meta name="theme-color" content="#0b2b2d">
<meta property="og:site_name" content="{SITE_NAME}">
<meta property="og:type" content="{og_type}">
<meta property="og:locale" content="{cfg["og_locale"]}">
<meta property="og:title" content="{esc_title}">
<meta property="og:description" content="{esc_desc}">
<meta property="og:url" content="{canonical_esc}">
{og_tags}<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc_title}">
<meta name="twitter:description" content="{esc_desc}">
<meta name="robots" content="index,follow,max-image-preview:large">
<link rel="icon" href="{root}/assets/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" sizes="180x180" href="{root}/assets/apple-touch-icon.png">
<link rel="manifest" href="/manifest.webmanifest">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<meta name="apple-mobile-web-app-title" content="FABL Lab">
<link rel="alternate" type="application/rss+xml" title="{SITE_NAME} — {cfg["label"]}" href="{root}/{lang_code}/feed.xml">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="{GOOGLE_FONTS_URL}" rel="stylesheet">
<link rel="stylesheet" href="{root}/assets/style.css">
{render_adsense_head()}{extra_head}</head>
<body>
{render_header(lang_code, root, posts_by_lang, slug=current_slug)}
{body_html}
{render_footer(lang_code, root, posts_by_lang)}
</body>
</html>
"""


def json_ld_script(data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return f'<script type="application/ld+json">{payload}</script>\n'


def rfc822_date(date_str: str) -> str:
    from datetime import datetime
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    y, m, d = (int(x) for x in date_str.split("-"))
    wd = datetime(y, m, d).weekday()
    return f"{days[wd]}, {d:02d} {months[m - 1]} {y} 00:00:00 +0000"


def build_feed(posts: list[dict], base_url: str, *, title: str, description: str, link: str, language: str | None) -> str:
    self_link = f"{base_url}/{'' if language is None else language + '/'}feed.xml"
    items = []
    for p in posts:
        post_link = f"{base_url}/{p['lang']}/{p['slug']}/"
        cats = "".join(
            f"<category>{html.escape(category_label(p['category'], p['lang']))}</category>" for _ in [0]
        )
        cats += "".join(f"<category>{html.escape(t)}</category>" for t in p["tags"])
        enc = ""
        if p["thumb"]:
            mime = {".webp": "image/webp", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}.get(
                Path(p["thumb"]).suffix.lower(), "image/png"
            )
            enc = f'<enclosure url="{html.escape(base_url + "/" + p["thumb"], quote=True)}" type="{mime}" length="0"/>'
        items.append(
            "    <item>\n"
            f"      <title>{html.escape(p['title'])}</title>\n"
            f"      <link>{html.escape(post_link)}</link>\n"
            f'      <guid isPermaLink="true">{html.escape(post_link)}</guid>\n'
            f"      <pubDate>{rfc822_date(p['date'])}</pubDate>\n"
            f"      <description>{html.escape(p['summary'])}</description>\n"
            f"      <language>{UI_LCL.get(p['lang'], p['lang'])}</language>\n"
            f"      {cats}{enc}\n"
            "    </item>"
        )
    lang_tag = f"    <language>{html.escape(language)}</language>\n" if language else ""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n"
        f"    <title>{html.escape(title)}</title>\n"
        f"    <link>{html.escape(link)}</link>\n"
        f"    <description>{html.escape(description)}</description>\n"
        f"{lang_tag}"
        f'    <atom:link href="{html.escape(self_link, quote=True)}" rel="self" type="application/rss+xml"/>\n'
        f"    <lastBuildDate>{rfc822_date(posts[0]['date']) if posts else rfc822_date(_date.today().isoformat())}</lastBuildDate>\n"
        + "\n".join(items)
        + "\n  </channel>\n</rss>\n"
    )


def build_all_feeds(posts_by_lang: dict[str, list[dict]], base_url: str) -> None:
    for cfg in LANGS:
        code = cfg["code"]
        posts = posts_by_lang.get(code, [])
        feed = build_feed(
            posts,
            base_url,
            title=f"{SITE_NAME} — {cfg['label']}",
            description=cfg["ui"]["home_sub"],
            link=f"{base_url}/{code}/",
            language=UI_LCL.get(code, code),
        )
        (OUT_DIR / code / "feed.xml").write_text(feed, encoding="utf-8")
    all_posts = [p for code in LANGS_ALL_ORDER for p in posts_by_lang.get(code, [])]
    all_posts.sort(key=lambda p: (p["date"], p["lang"], p["slug"]), reverse=True)
    root_feed = build_feed(
        all_posts,
        base_url,
        title=f"{SITE_NAME} — All languages",
        description="Product analysis in 9 languages: ingredient, formulation, technology, evidence, cautions.",
        link=f"{base_url}/",
        language=None,
    )
    (OUT_DIR / "feed.xml").write_text(root_feed, encoding="utf-8")


# --------------------------------------------------------------------------
# Share bar
# --------------------------------------------------------------------------
def render_share_bar(code: str, url: str, title: str) -> str:
    s = SHARE_I18N.get(code, SHARE_I18N["ko"])
    text = f"{title}\n{url}"
    enc_url = quote(url, safe="")
    enc_title = quote(title, safe="")
    enc_text = quote(text, safe="")
    wa_href = f"https://wa.me/?text={enc_text}"
    viber_href = f"viber://forward?text={enc_text}"
    fb_href = f"https://www.facebook.com/sharer/sharer.php?u={enc_url}"
    tg_href = f"https://t.me/share/url?url={enc_url}&text={enc_title}"

    def link_btn(cls: str, href: str, icon: str, label: str, new_tab: bool = True) -> str:
        target = ' target="_blank" rel="noopener noreferrer"' if new_tab else ""
        return (
            f'<a class="share-btn {cls}" href="{html.escape(href, quote=True)}"{target}>'
            f'<span class="share-ico" aria-hidden="true">{SHARE_ICONS[icon]}</span>'
            f'<span class="share-label">{html.escape(label)}</span>'
            "</a>"
        )

    esc_url_attr = html.escape(url, quote=True)
    esc_title_attr = html.escape(title, quote=True)
    esc_copied_attr = html.escape(s["copied"], quote=True)
    return f"""<section class="share-bar" aria-label="{html.escape(s["title"], quote=True)}">
  <p class="share-title">{html.escape(s["title"])}</p>
  <div class="share-actions">
    {link_btn("share-whatsapp", wa_href, "whatsapp", "WhatsApp")}
    {link_btn("share-viber", viber_href, "viber", "Viber", new_tab=False)}
    {link_btn("share-facebook", fb_href, "facebook", "Facebook")}
    {link_btn("share-telegram", tg_href, "telegram", "Telegram")}
    <button type="button" class="share-btn share-copy" data-share-url="{esc_url_attr}" data-copied="{esc_copied_attr}"><span class="share-ico" aria-hidden="true">{SHARE_ICONS["copy"]}</span><span class="share-label" aria-live="polite">{html.escape(s["copy"])}</span></button>
    <button type="button" class="share-btn share-native" data-share-url="{esc_url_attr}" data-share-title="{esc_title_attr}" hidden><span class="share-ico" aria-hidden="true">{SHARE_ICONS["share"]}</span><span class="share-label">{html.escape(s["share"])}</span></button>
  </div>
</section>
<script>
(function () {{
  var bar = document.currentScript && document.currentScript.previousElementSibling;
  if (!bar || !bar.classList || !bar.classList.contains("share-bar")) bar = document.querySelector(".share-bar");
  if (!bar) return;
  var nativeBtn = bar.querySelector(".share-native");
  if (nativeBtn && typeof navigator.share === "function") nativeBtn.hidden = false;
  if (nativeBtn) nativeBtn.addEventListener("click", function () {{
    var payload = {{
      title: nativeBtn.getAttribute("data-share-title") || document.title,
      url: nativeBtn.getAttribute("data-share-url") || window.location.href
    }};
    try {{
      var p = navigator.share(payload);
      if (p && typeof p.catch === "function") p.catch(function () {{}});
    }} catch (e) {{}}
  }});
  var copyBtn = bar.querySelector(".share-copy");
  if (!copyBtn) return;
  var label = copyBtn.querySelector(".share-label");
  var original = label ? label.textContent : "";
  var copied = copyBtn.getAttribute("data-copied") || original;
  var timer = null;
  function legacyCopy(text) {{
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.top = "0";
    ta.style.left = "-9999px";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    ta.setSelectionRange(0, text.length);
    var ok = false;
    try {{ ok = document.execCommand("copy"); }} catch (e) {{}}
    document.body.removeChild(ta);
    return ok;
  }}
  function showCopied() {{
    if (!label) return;
    copyBtn.classList.add("is-copied");
    label.textContent = copied;
    clearTimeout(timer);
    timer = setTimeout(function () {{
      copyBtn.classList.remove("is-copied");
      label.textContent = original;
    }}, 2200);
  }}
  function fallback(text) {{ if (legacyCopy(text)) showCopied(); }}
  copyBtn.addEventListener("click", function () {{
    var url = copyBtn.getAttribute("data-share-url") || window.location.href;
    if (navigator.clipboard && window.isSecureContext) {{
      navigator.clipboard.writeText(url).then(showCopied, function () {{ fallback(url); }});
    }} else {{
      fallback(url);
    }}
  }});
}})();
</script>"""


# --------------------------------------------------------------------------
# Page builders
# --------------------------------------------------------------------------
def render_card(post: dict, root: str) -> str:
    ui = LANG_BY_CODE[post["lang"]]["ui"]
    thumb_html = ""
    if post["thumb"]:
        thumb_html = (
            '<div class="card-thumb">'
            f'<img src="{root}/{html.escape(post["thumb"], quote=True)}" alt="" loading="lazy" width="1200" height="630">'
            "</div>"
        )
    tags_html = " ".join(f"#{html.escape(t)}" for t in post["tags"][:3])
    return (
        f'<article class="post-card" data-cat="{post["category"]}">'
        f'<a class="card-inner" href="{post["slug"]}/">'
        f"{thumb_html}"
        '<div class="card-body">'
        '<div class="card-meta">'
        f'<span class="chip-cat chip-{post["category"]}">{html.escape(category_label(post["category"], post["lang"]))}</span>'
        f'<time datetime="{post["date"]}">{format_date(post["date"], post["lang"])}</time>'
        "</div>"
        f'<h3 class="card-title">{html.escape(post["title"])}</h3>'
        f'<p class="card-summary">{html.escape(post["summary"])}</p>'
        '<div class="card-foot">'
        f'<span class="card-tags">{tags_html}</span>'
        f'<span class="card-read">{html.escape(ui["min_read"].format(n=post["minutes"]))} <span class="arrow" aria-hidden="true">→</span></span>'
        "</div>"
        "</div>"
        "</a>"
        "</article>"
    )


def render_filter(code: str, counts: dict[str, int]) -> str:
    ui = LANG_BY_CODE[code]["ui"]
    total = counts.get("all", 0)
    chips = []
    for idx, cat in enumerate(CATEGORIES):
        label = category_label(cat, code)
        n = counts.get(cat, 0)
        pressed = "true" if idx == 0 else "false"
        active = " is-active" if idx == 0 else ""
        chips.append(
            f'<button type="button" class="filter-chip{active}" data-filter="{cat}" aria-pressed="{pressed}">'
            f'<span>{html.escape(label)}</span><span class="filter-count">{n if cat != "all" else total}</span></button>'
        )
    return (
        '<div class="filter-bar" role="group" aria-label="' + html.escape(ui["filter_label"], quote=True) + '">'
        f'{"".join(chips)}</div>'
        f'<p class="filter-empty" hidden>{html.escape(ui["filter_empty"])}</p>'
        """<script>
(function () {
  var bar = document.querySelector(".filter-bar");
  if (!bar) return;
  var empty = document.querySelector(".filter-empty");
  bar.addEventListener("click", function (ev) {
    var btn = ev.target.closest(".filter-chip");
    if (!btn) return;
    var cat = btn.getAttribute("data-filter");
    var cards = Array.prototype.slice.call(document.querySelectorAll(".post-card"));
    bar.querySelectorAll(".filter-chip").forEach(function (b) {
      var on = b === btn;
      b.classList.toggle("is-active", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
    var shown = 0;
    cards.forEach(function (card) {
      var ok = cat === "all" || card.getAttribute("data-cat") === cat;
      card.hidden = !ok;
      if (ok) shown++;
    });
    if (empty) empty.hidden = shown !== 0;
  });
})();
</script>"""
    )


def build_lang_home(cfg: dict, posts: list[dict], posts_by_lang: dict, base_url: str, default_og: str | None) -> str:
    code = cfg["code"]
    ui = cfg["ui"]
    root = ".."
    canonical = f"{base_url}/{code}/"

    if not posts:
        body = f"""<main id="content">
  <section class="coming-soon">
    <div class="coming-inner">
      <p class="eyebrow">FABL Product Lab · {html.escape(cfg["label"])}</p>
      <span class="chip-soon">{html.escape(ui["coming_tag"])}</span>
      <h1 class="coming-title">{html.escape(ui["coming_title"])}</h1>
      <p class="coming-body">{html.escape(ui["coming_body"])}</p>
      <a class="btn-primary" href="{root}/{DEFAULT_LANG}/">{html.escape(ui["coming_back"])} <span class="dir-arrow" aria-hidden="true">→</span></a>
    </div>
  </section>
</main>"""
        ld = {
            "@context": "https://schema.org",
            "@type": "WebPage",
            "name": ui["coming_title"],
            "url": canonical,
            "inLanguage": code,
        }
        extra = render_hreflang_alternates(base_url, posts_by_lang) + json_ld_script(home_graph_ld(base_url)) + json_ld_script(ld)
        return render_shell(
            lang_code=code, root=root, posts_by_lang=posts_by_lang, current_slug=None,
            title=f'{ui["coming_title"]} — {SITE_NAME}', description=ui["coming_body"],
            canonical=canonical, og_type="website", og_image=default_og, body_html=body, extra_head=extra,
        )

    counts = {"all": len(posts)}
    for cat in CATEGORIES[1:]:
        counts[cat] = sum(1 for p in posts if p["category"] == cat)
    cards = "\n".join(render_card(p, root) for p in posts)
    count_text = ui["posts_count"].format(n=len(posts))
    principles = "".join(
        f'<li class="principle"><span class="principle-num">{idx:02d}</span>'
        f'<h3 class="principle-title">{html.escape(t)}</h3>'
        f'<p class="principle-body">{html.escape(b)}</p></li>'
        for idx, (t, b) in enumerate(ui["principles"], start=1)
    )
    first_post = posts[0]["slug"]
    body = f"""<main id="content">
  <section class="hero">
    <div class="hero-inner">
      <p class="eyebrow">Product Lab · {html.escape(cfg["label"])}</p>
      <h1 class="hero-title">{ui["home_title_html"]}</h1>
      <p class="hero-lede">{html.escape(ui["home_sub"])}</p>
      <div class="hero-actions">
        <a class="btn-primary" href="{first_post}/">{html.escape(ui["cta_post"])} <span class="dir-arrow" aria-hidden="true">→</span></a>
        <a class="btn-ghost" href="{ABOUT_SLUG}/">{html.escape(ui["cta_about"])}</a>
      </div>
      <p class="hero-note">{html.escape(ui["hero_note"])}</p>
    </div>
  </section>

  <section class="principles" aria-label="{html.escape(ui["principles_title"], quote=True)}">
    <div class="section-inner">
      <div class="section-head">
        <h2>{html.escape(ui["principles_title"])}</h2>
        <span class="section-count">5</span>
      </div>
      <ol class="principle-grid">{principles}</ol>
    </div>
  </section>

  <section class="posts" aria-label="{html.escape(ui["latest"], quote=True)}">
    <div class="section-inner">
      <div class="section-head">
        <h2>{html.escape(ui["latest"])}</h2>
        <span class="section-count">{html.escape(count_text)}</span>
      </div>
      {render_filter(code, counts)}
      <div class="card-grid">
{cards}
      </div>
    </div>
  </section>

  <div class="section-inner">
    {render_share_bar(code, canonical, f'{SITE_NAME} — {ui["home_title_plain"]}')}
  </div>
</main>"""
    ld = {
        "@context": "https://schema.org",
        "@type": "Blog",
        "name": f"{SITE_NAME} — {cfg['label']}",
        "url": canonical,
        "inLanguage": code,
        "description": ui["home_sub"],
        "publisher": {"@type": "Organization", "name": SITE_NAME},
        "blogPost": [
            {
                "@type": "BlogPosting",
                "headline": p["title"],
                "url": f"{base_url}/{code}/{p['slug']}/",
                "datePublished": p["date"],
            }
            for p in posts
        ],
    }
    extra = render_hreflang_alternates(base_url, posts_by_lang) + json_ld_script(home_graph_ld(base_url)) + json_ld_script(ld)
    extra = f'<meta name="last-modified" content="{posts[0]["date"]}">\n' + extra
    title = f'{SITE_NAME} — {ui["home_title_plain"]}'
    return render_shell(
        lang_code=code, root=root, posts_by_lang=posts_by_lang, current_slug=None,
        title=title, description=ui["home_sub"], canonical=canonical, og_type="website",
        og_image=default_og, body_html=body, extra_head=extra,
    )


def build_post_page(post: dict, posts: list[dict], posts_by_lang: dict, base_url: str) -> str:
    code = post["lang"]
    ui = LANG_BY_CODE[code]["ui"]
    root = "../.."
    canonical = f"{base_url}/{code}/{post['slug']}/"

    body_md = strip_first_h1(post["body"])
    md_html = render_markdown(body_md, {"slug": post["slug"], "root": root})
    md_html = inject_article_ads(md_html)

    idx = next(i for i, p in enumerate(posts) if p["slug"] == post["slug"])
    older = posts[idx + 1] if idx + 1 < len(posts) else None
    newer = posts[idx - 1] if idx - 1 >= 0 else None

    def nav_card(target: dict | None, label: str, cls: str) -> str:
        if not target:
            return '<span class="nav-placeholder" aria-hidden="true"></span>'
        arrow = "←" if cls == "nav-prev" else "→"
        arrow_span = f'<span class="dir-arrow" aria-hidden="true">{arrow}</span>'
        label_html = f'{arrow_span} {html.escape(label)}' if cls == "nav-prev" else f'{html.escape(label)} {arrow_span}'
        return (
            f'<a class="nav-card {cls}" href="{root}/{code}/{target["slug"]}/">'
            f'<span class="nav-label">{label_html}</span>'
            f'<span class="nav-title">{html.escape(target["title"])}</span>'
            "</a>"
        )

    post_nav = (
        '<nav class="post-nav" aria-label="Posts">'
        f'{nav_card(older, ui["prev"], "nav-prev")}'
        f'{nav_card(newer, ui["next"], "nav-next")}'
        "</nav>"
    )

    body = f"""<main id="content">
  <div class="post-wrap">
    <nav class="crumbs" aria-label="Breadcrumb">
      <a href="{root}/{code}/"><span class="dir-arrow" aria-hidden="true">←</span>&nbsp;{html.escape(ui["all_posts"])}</a>
    </nav>
    <article class="post">
      <header class="post-header">
        <span class="chip-cat chip-{post["category"]}">{html.escape(category_label(post["category"], code))}</span>
        <h1 class="post-title">{html.escape(post["title"])}</h1>
        <div class="post-meta">
          <time datetime="{post["date"]}">{format_date(post["date"], code, long=True)}</time>
          <span class="dot" aria-hidden="true">·</span>
          <span>{html.escape(ui["min_read"].format(n=post["minutes"]))}</span>
        </div>
        <div class="post-rule" aria-hidden="true"></div>
      </header>
      <div class="post-body prose">
{md_html}
      </div>
      {render_share_bar(code, canonical, post["title"])}
    </article>
    {post_nav}
    <div class="back-row">
      <a class="btn-ghost" href="{root}/{code}/"><span class="dir-arrow" aria-hidden="true">←</span>&nbsp;{html.escape(ui["back_all"])}</a>
    </div>
  </div>
</main>"""

    og_image = f"{base_url}/{post['thumb']}" if post["thumb"] else None

    ld = {
        "@context": "https://schema.org",
        "@type": "BlogPosting",
        "headline": post["title"],
        "description": post["summary"],
        "datePublished": post["date"],
        "dateModified": post["date"],
        "inLanguage": code,
        "articleSection": category_label(post["category"], code),
        "url": canonical,
        "mainEntityOfPage": canonical,
        "author": {"@type": "Organization", "name": SITE_NAME},
        "publisher": {"@type": "Organization", "name": SITE_NAME},
    }
    if post["tags"]:
        ld["keywords"] = ", ".join(post["tags"])
    if og_image:
        ld["image"] = [og_image]

    extra = render_hreflang_alternates(base_url, posts_by_lang, slug=post["slug"]) + json_ld_script(ld)
    return render_shell(
        lang_code=code, root=root, posts_by_lang=posts_by_lang, current_slug=post["slug"],
        title=f'{post["title"]} — {SITE_NAME}', description=post["summary"], canonical=canonical,
        og_type="article", og_image=og_image, body_html=body, extra_head=extra,
    )


def build_about_page(cfg: dict, posts_by_lang: dict, base_url: str, default_og: str | None) -> str:
    code, a, root = cfg["code"], ABOUT[cfg["code"]], "../.."
    canonical = f"{base_url}/{code}/{ABOUT_SLUG}/"
    sections = "\n".join(f"<h2>{html.escape(h)}</h2>\n<p>{html.escape(t)}</p>" for h, t in a["sections"])
    principles = "".join(
        f'<li class="principle"><span class="principle-num">{idx:02d}</span>'
        f'<h3 class="principle-title">{html.escape(t)}</h3>'
        f'<p class="principle-body">{html.escape(b)}</p></li>'
        for idx, (t, b) in enumerate(cfg["ui"]["principles"], start=1)
    )
    body = f"""<main id="content">
  <div class="post-wrap">
    <nav class="crumbs" aria-label="Breadcrumb">
      <a href="{root}/{code}/"><span class="dir-arrow" aria-hidden="true">←</span>&nbsp;{html.escape(cfg["ui"]["all_posts"])}</a>
    </nav>
    <article class="post about">
      <header class="post-header">
        <p class="eyebrow">FABL Product Lab</p>
        <h1 class="post-title">{html.escape(a["title"])}</h1>
        <p class="about-lead">{html.escape(a["lead"])}</p>
        <div class="post-rule" aria-hidden="true"></div>
      </header>
      <div class="post-body prose">
{sections}
      </div>
      <section class="principles principles-inline" aria-label="{html.escape(cfg["ui"]["principles_title"], quote=True)}">
        <div class="section-head"><h2>{html.escape(cfg["ui"]["principles_title"])}</h2><span class="section-count">5</span></div>
        <ol class="principle-grid">{principles}</ol>
      </section>
      <p class="about-note">{html.escape(a["note"])}</p>
      <p class="about-more"><a href="{html.escape(ABOUT["more_url"], quote=True)}" target="_blank" rel="noopener noreferrer">{html.escape(a["more_label"])} <span aria-hidden="true">↗</span></a></p>
      {render_share_bar(code, canonical, a["title"])}
    </article>
  </div>
</main>"""
    ld = {
        "@context": "https://schema.org",
        "@type": "AboutPage",
        "name": a["title"],
        "description": a["lead"],
        "url": canonical,
        "inLanguage": code,
        "publisher": {"@type": "Organization", "name": SITE_NAME, "founder": {"@type": "Person", "name": "Semih LEE"}},
    }
    return render_shell(
        lang_code=code, root=root, posts_by_lang=posts_by_lang, current_slug=ABOUT_SLUG,
        title=f'{a["title"]} — {SITE_NAME}', description=a["lead"], canonical=canonical,
        og_type="website", og_image=default_og, body_html=body,
        extra_head=render_hreflang_alternates(base_url, posts_by_lang, slug=ABOUT_SLUG) + json_ld_script(ld),
    )


CHOOSER_INTRO = {
    "ko": "언어를 선택하세요",
    "tr": "Dil seçin",
    "bg": "Изберете език",
    "ru": "Выберите язык",
    "de": "Sprache wählen",
    "ar": "اختر اللغة",
    "th": "เลือกภาษา",
    "fa": "زبان را انتخاب کنید",
    "ky": "Тилди тандаңыз",
    "en": "Choose a language",
}


def build_root_chooser(base_url: str, default_og: str | None) -> str:
    og_image = f'<meta property="og:image" content="{html.escape(default_og, quote=True)}">' if default_og else ""
    cards = "".join(
        f'<a class="lang-card" href="{cfg["code"]}/" hreflang="{cfg["code"]}" lang="{cfg["html_lang"]}" dir="{cfg["dir"]}">'
        f'<span class="lang-card-name">{html.escape(cfg["label"])}</span>'
        f'<span class="lang-card-code">{cfg["code"]}</span></a>'
        for cfg in LANGS
    )
    intro = " · ".join(CHOOSER_INTRO[code] for code in LANGS_ALL_ORDER)
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{SITE_NAME} — 제품 분석 · 10개국어</title>
<meta name="description" content="FABL Product Lab — 공개 자료로 제품의 성분·배합·기술·근거·주의사항을 분석하는 다국어 연구소 (한국어 · Türkçe · Български · Русский · Deutsch · العربية · ไทย · فارسی · Кыргызча · English)">
<link rel="canonical" href="{html.escape(base_url, quote=True)}/">
<meta name="theme-color" content="#0b2b2d">
<meta property="og:site_name" content="{SITE_NAME}">
<meta property="og:type" content="website">
<meta property="og:title" content="{SITE_NAME}">
<meta property="og:description" content="제품을 성분부터 깊이 읽는 연구소 · 10개국어">
<meta property="og:url" content="{html.escape(base_url, quote=True)}/">
{og_image}
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="assets/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" sizes="180x180" href="assets/apple-touch-icon.png">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="alternate" type="application/rss+xml" title="{SITE_NAME} — All languages" href="feed.xml">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="{GOOGLE_FONTS_URL}" rel="stylesheet">
<link rel="stylesheet" href="assets/style.css">
<link rel="alternate" hreflang="x-default" href="{html.escape(base_url, quote=True)}/">
{"".join(f'<link rel="alternate" hreflang="{cfg["code"]}" href="{base_url}/{cfg["code"]}/">' for cfg in LANGS)}
{render_adsense_head()}{json_ld_script(home_graph_ld(base_url))}</head>
<body class="chooser-page">
<main id="content" class="chooser">
  <div class="chooser-inner">
    <p class="chooser-brand">{BRAND_SVG}<span>{SITE_NAME}</span></p>
    <p class="chooser-tag">{SITE_TAGLINE}</p>
    <h1 class="chooser-title">제품을, 성분부터 깊이 읽는 연구소</h1>
    <p class="chooser-intro">{html.escape(intro)}</p>
    <nav class="lang-cards" aria-label="Language">{cards}</nav>
    <p class="chooser-note">애터미 공식 사이트가 아닌 독립 분석 사이트입니다. 질병의 진단·치료·예방을 위한 정보가 아니며, 개인별 결과나 수입을 보장하지 않습니다.</p>
  </div>
</main>
<script>
(function () {{
  var supported = {json.dumps(LANGS_ALL_ORDER)};
  var fallback = "{DEFAULT_LANG}";
  var params = new URLSearchParams(window.location.search);
  if (params.has("stay")) return;
  try {{
    if (sessionStorage.getItem("lab_lang_seen")) return;
    sessionStorage.setItem("lab_lang_seen", "1");
  }} catch (e) {{}}
  var prefer = (navigator.languages && navigator.languages.length ? navigator.languages : [navigator.language || ""]) || [];
  for (var i = 0; i < prefer.length; i++) {{
    var code = String(prefer[i] || "").toLowerCase().split("-")[0];
    if (supported.indexOf(code) !== -1) {{ window.location.replace(code + "/"); return; }}
  }}
  window.location.replace(fallback + "/");
}})();
</script>
</body>
</html>
"""


def build_404(base_url: str) -> str:
    path_prefix = urlparse(base_url).path.rstrip("/")
    lang_home = f"{path_prefix}/{DEFAULT_LANG}/"
    return f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>페이지를 찾을 수 없습니다 — {SITE_NAME}</title>
<meta name="robots" content="noindex">
<link rel="icon" href="{path_prefix}/assets/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" sizes="180x180" href="{path_prefix}/assets/apple-touch-icon.png">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="{GOOGLE_FONTS_URL}" rel="stylesheet">
<link rel="stylesheet" href="{path_prefix}/assets/style.css">
{render_adsense_head()}</head>
<body>
<main id="content">
  <section class="coming-soon">
    <div class="coming-inner">
      <p class="eyebrow">FABL Product Lab</p>
      <span class="chip-soon">404</span>
      <h1 class="coming-title">페이지를 찾을 수 없습니다</h1>
      <p class="coming-body">주소가 바뀌었거나 아직 준비 중인 페이지입니다. 아래 버튼으로 연구소 첫 화면으로 돌아가세요.</p>
      <a class="btn-primary" href="{lang_home}"><span aria-hidden="true">←</span>&nbsp;한국어 홈으로</a>
    </div>
  </section>
</main>
</body>
</html>
"""


def build_sitemap(posts_by_lang: dict[str, list[dict]], base_url: str) -> str:
    rows = [(f"{base_url}/", None, "daily", "0.8")]
    for cfg in LANGS:
        code = cfg["code"]
        posts = posts_by_lang.get(code, [])
        latest = posts[0]["date"] if posts else None
        rows.append((f"{base_url}/{code}/", latest, "daily" if posts else "monthly", "0.9" if posts else "0.3"))
        rows.append((f"{base_url}/{code}/{ABOUT_SLUG}/", None, "monthly", "0.5"))
        for p in posts:
            rows.append((f"{base_url}/{code}/{p['slug']}/", p["date"], "monthly", "0.7"))
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, lastmod, freq, prio in rows:
        lines.append("  <url>")
        lines.append(f"    <loc>{html.escape(loc, quote=True)}</loc>")
        if lastmod:
            lines.append(f"    <lastmod>{lastmod}</lastmod>")
        lines.append(f"    <changefreq>{freq}</changefreq>")
        lines.append(f"    <priority>{prio}</priority>")
        lines.append("  </url>")
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def build_robots(base_url: str) -> str:
    return f"User-agent: *\nAllow: /\n\nSitemap: {base_url}/sitemap.xml\n"


def build_posts_json(posts_by_lang: dict[str, list[dict]], base_url: str) -> str:
    all_posts = [p for code in LANGS_ALL_ORDER for p in posts_by_lang.get(code, [])]
    all_posts.sort(key=lambda p: (p["date"], p["lang"], p["slug"]), reverse=True)
    items = []
    for p in all_posts:
        items.append(
            {
                "title": p["title"],
                "lang": p["lang"],
                "date": p["date"],
                "category": p["category"],
                "category_label": category_label(p["category"], p["lang"]),
                "slug": p["slug"],
                "url": f"{base_url}/{p['lang']}/{p['slug']}/",
                "summary": p["summary"],
                "tags": p["tags"],
                "image": f"{base_url}/{p['thumb']}" if p["thumb"] else None,
                "reading_minutes": p["minutes"],
            }
        )
    payload = {
        "site": SITE_NAME,
        "base_url": base_url,
        "languages": LANGS_ALL_ORDER,
        "generated": _date.today().isoformat(),
        "count": len(items),
        "posts": items,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def home_graph_ld(base_url: str) -> dict:
    """Site-wide JSON-LD (@graph: WebSite + Organization) for homepages."""
    org_id = f"{base_url}/#organization"
    site_id = f"{base_url}/#website"
    return {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebSite",
                "@id": site_id,
                "url": f"{base_url}/",
                "name": SITE_NAME,
                "description": "공개 자료로 제품의 성분·배합·기술·근거·주의사항을 분석하는 10개국어 연구소 (한국어 · Türkçe · Български · Русский · Deutsch · العربية · ไทย · فارسی · Кыргызча · English)",
                "inLanguage": LANGS_ALL_ORDER,
                "publisher": {"@id": org_id},
            },
            {
                "@type": "Organization",
                "@id": org_id,
                "name": SITE_NAME,
                "url": f"{base_url}/",
                "description": "공개된 자료만으로 제품의 성분·배합·기술·근거·주의사항을 정리하는 10개국어 독립 분석 사이트입니다.",
                "logo": {
                    "@type": "ImageObject",
                    "url": f"{base_url}/assets/icon-512.png",
                    "width": 512,
                    "height": 512,
                },
                "founder": {"@type": "Person", "name": "Semih LEE"},
            },
        ],
    }


def _md_text(value: str) -> str:
    """Flatten a plain-text title for safe use inside a Markdown link label."""
    return " ".join(str(value).split()).replace("[", "\\[").replace("]", "\\]")


def build_llms_txt(posts_by_lang: dict[str, list[dict]], base_url: str) -> str:
    """llms.txt (https://llmstxt.org) — regenerated on every build from live posts."""
    lines: list[str] = [
        f"# {SITE_NAME}",
        "",
        "> 공개된 자료만으로 제품의 성분·배합·기술·근거·주의사항을 정리하는 10개국어 독립 분석 사이트입니다. 제품을 사라고 권하는 곳이 아니라, 제품을 읽는 곳입니다.",
        "",
        "FABL Product Lab은 애터미의 공식 사이트가 아니며, 애터미로부터 검토나 승인을 받지 않았습니다. 제품명과 상표는 각 소유자의 것입니다. 질병의 진단·치료·예방을 위한 정보가 아니며, 개인별 결과나 수입을 보장하지 않습니다.",
        "",
        "## Homepages",
        "",
    ]
    for cfg in LANGS:
        code = cfg["code"]
        count = len(posts_by_lang.get(code, []))
        lines.append(f"- [{_md_text(cfg['label'])} ({code})]({base_url}/{code}/) — {count} posts")
    lines += ["", "## About", ""]
    for cfg in LANGS:
        code = cfg["code"]
        lines.append(f"- [{_md_text(ABOUT[code]['nav'])} ({cfg['label']})]({base_url}/{code}/{ABOUT_SLUG}/)")
    lines += ["", "## Product analyses", ""]
    for cfg in LANGS:
        code = cfg["code"]
        posts = sorted(posts_by_lang.get(code, []), key=lambda p: p["slug"])
        if not posts:
            continue
        lines.append(f"### {cfg['label']} ({code})")
        lines.append("")
        for p in posts:
            lines.append(f"- [{_md_text(p['title'])}]({base_url}/{code}/{p['slug']}/) — {p['date']}")
        lines.append("")
    lines += [
        "## Resources",
        "",
        f"- [Sitemap]({base_url}/sitemap.xml) — every page on the site",
        f"- [posts.json]({base_url}/posts.json) — machine-readable index of every post (title, url, date, category, summary, tags, image, reading time)",
        f"- [RSS feed (all languages)]({base_url}/feed.xml) — per-language feeds at /<lang>/feed.xml",
        f"- [robots.txt]({base_url}/robots.txt)",
        "",
    ]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Verification
# --------------------------------------------------------------------------
LINK_ATTR_RE = re.compile(r'(?:href|src)="([^"]+)"')


def verify_output(base_url: str) -> tuple[int, int, list[str]]:
    pages = 0
    links = 0
    broken: list[str] = []
    base_path = urlparse(base_url).path.rstrip("/")
    for html_path in sorted(OUT_DIR.rglob("*.html")):
        pages += 1
        text = html_path.read_text(encoding="utf-8")
        for m in LINK_ATTR_RE.finditer(text):
            target = html.unescape(m.group(1))
            if not target or target.startswith(("http://", "https://", "mailto:", "tel:", "#", "data:", "javascript:", "viber://", "whatsapp://", "tg://")):
                continue
            if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", target):
                continue
            links += 1
            clean = target.split("#")[0].split("?")[0]
            if not clean:
                continue
            if clean.startswith("/"):
                if base_path and (clean == base_path or clean.startswith(base_path + "/")):
                    clean = clean[len(base_path):] or "/"
                fallback = OUT_DIR / clean.lstrip("/")
            else:
                fallback = (html_path.parent / clean).resolve()
            if clean.endswith("/") or fallback.is_dir():
                if not (fallback / "index.html").exists():
                    broken.append(f"{html_path.relative_to(OUT_DIR)} -> {target} (missing index.html)")
            elif not fallback.exists():
                broken.append(f"{html_path.relative_to(OUT_DIR)} -> {target} (missing file)")
    return pages, links, broken


# --------------------------------------------------------------------------
# Main build
# --------------------------------------------------------------------------
def build(base_url: str, cname: str = DEFAULT_CNAME) -> None:
    base_url = base_url.rstrip("/")
    posts_by_lang, warnings = load_posts()
    for w in warnings:
        print(f"  warning: {w}")

    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    OUT_DIR.mkdir(parents=True)

    if ASSETS_DIR.is_dir():
        shutil.copytree(ASSETS_DIR, OUT_DIR / "assets")
    (OUT_DIR / "assets").mkdir(exist_ok=True)
    for static_file in sorted(STATIC_DIR.iterdir()):
        if static_file.is_file():
            if static_file.name in ("manifest.webmanifest", "ads.txt"):
                shutil.copy2(static_file, OUT_DIR / static_file.name)
            else:
                shutil.copy2(static_file, OUT_DIR / "assets" / static_file.name)

    default_og = f"{base_url}/assets/og-default.png"

    total_posts = 0
    for cfg in LANGS:
        code = cfg["code"]
        posts = posts_by_lang.get(code, [])
        total_posts += len(posts)
        lang_dir = OUT_DIR / code
        lang_dir.mkdir(parents=True, exist_ok=True)
        (lang_dir / "index.html").write_text(
            build_lang_home(cfg, posts, posts_by_lang, base_url, default_og), encoding="utf-8"
        )
        (lang_dir / ABOUT_SLUG).mkdir(exist_ok=True)
        (lang_dir / ABOUT_SLUG / "index.html").write_text(
            build_about_page(cfg, posts_by_lang, base_url, default_og), encoding="utf-8"
        )
        for post in posts:
            post_dir = lang_dir / post["slug"]
            post_dir.mkdir(parents=True, exist_ok=True)
            page = build_post_page(post, posts, posts_by_lang, base_url)
            (post_dir / "index.html").write_text(page, encoding="utf-8")
            print(f"  built {code}/{post['slug']}/  ({post['minutes']} min, {post['category']})")

    (OUT_DIR / "index.html").write_text(build_root_chooser(base_url, default_og), encoding="utf-8")
    (OUT_DIR / "404.html").write_text(build_404(base_url), encoding="utf-8")
    (OUT_DIR / "sitemap.xml").write_text(build_sitemap(posts_by_lang, base_url), encoding="utf-8")
    (OUT_DIR / "robots.txt").write_text(build_robots(base_url), encoding="utf-8")
    (OUT_DIR / "posts.json").write_text(build_posts_json(posts_by_lang, base_url), encoding="utf-8")
    (OUT_DIR / "llms.txt").write_text(build_llms_txt(posts_by_lang, base_url), encoding="utf-8")
    build_all_feeds(posts_by_lang, base_url)
    if cname:
        (OUT_DIR / "CNAME").write_text(cname + "\n", encoding="utf-8")
    (OUT_DIR / ".nojekyll").write_text("", encoding="utf-8")

    pages, links, broken = verify_output(base_url)
    print(f"Built {total_posts} articles across {len(LANGS)} languages -> {OUT_DIR.relative_to(ROOT)}/")
    print(f"Verified {pages} pages, {links} local links/images: {len(broken)} broken")
    if broken:
        for b in broken:
            print(f"  BROKEN: {b}")
        raise SystemExit("Build finished with broken links.")


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the FABL Product Lab static site into docs/.")
    ap.add_argument("--base-url", default=DEFAULT_BASE_URL, help=f"site root URL (default: {DEFAULT_BASE_URL})")
    ap.add_argument("--cname", default=DEFAULT_CNAME, help=f"custom domain written to docs/CNAME (default: {DEFAULT_CNAME}; empty to skip)")
    ap.add_argument("--serve", type=int, metavar="PORT", help="serve docs/ locally after building")
    args = ap.parse_args()
    build(args.base_url, args.cname)

    if args.serve:
        import http.server
        import socketserver

        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(OUT_DIR))
        socketserver.TCPServer.allow_reuse_address = True
        with socketserver.TCPServer(("", args.serve), handler) as httpd:
            print(f"Serving docs/ at http://localhost:{args.serve}/  (Ctrl+C to stop)")
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""
KU-Compass AI Semi-Realtime WE人(위인전) Notice Collector
Runs daily via GitHub Actions (08:00 KST) with Python 3 stdlib only.
Fetches public Konkuk University extracurricular/notice boards and writes wein_data.json.
"""
import datetime
import html
import json
import os
import re
import ssl
import urllib.parse
import urllib.request

KST = datetime.timezone(datetime.timedelta(hours=9))
NOW_KST = datetime.datetime.now(KST)

BOARDS = [
    {
        "org": "WE人교육센터",
        "url": "https://weinedu.konkuk.ac.kr/weinedu/13087/subview.do",
        "base": "https://weinedu.konkuk.ac.kr",
        "default_cat": "위인전 비교과",
    },
    {
        "org": "심리상담센터",
        "url": "https://counsel.konkuk.ac.kr/counsel/15138/subview.do",
        "base": "https://counsel.konkuk.ac.kr",
        "default_cat": "위인전 비교과",
    },
    {
        "org": "대학혁신지원사업단",
        "url": "https://www.konkuk.ac.kr/ui/13836/subview.do",
        "base": "https://www.konkuk.ac.kr",
        "default_cat": "교내 공모전",
    },
]

INCLUDE_KEYWORDS = (
    "비교과", "위인전", "공모전", "특강", "워크숍", "서포터즈", "멘토링",
    "마일리지", "KUM", "집단상담", "부트캠프", "경진대회", "장학", "튜터링",
    "인턴", "취업", "진로", "AI", "SW", "글로벌", "역량", "KUCCA", "모집",
)


def fetch_html(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; KU-Compass-AI-Bot/1.0; +https://cashruner0112-arch.github.io/ku-compass-ai/)"
        },
    )
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        raw = resp.read()
        return raw.decode("utf-8", errors="replace")


def classify_item(title: str, default_cat: str):
    t = title.lower()
    if any(k in title for k in ("공모전", "경진대회", "해커톤", "수기")):
        cat, pillar, plabel, kum = "교내 공모전", "creative", "창의적 전문인", 30
    elif any(k in title for k in ("취업", "특강", "채용", "인턴", "토익", "글로벌", "어학")):
        cat, pillar, plabel, kum = "취업·특강", "global", "선도적 세계인", 20
    elif any(k in title for k in ("면제", "KUCCA", "졸업", "수강", "학사")):
        cat, pillar, plabel, kum = "학사·필수", "practical", "실천적 사회인", 10
    else:
        cat = default_cat
        if any(k in t for k in ("ai", "sw", "코딩", "데이터", "반도체", "창의", "부트캠프")):
            pillar, plabel, kum = "creative", "창의적 전문인", 40
        elif any(k in title for k in ("글로벌", "영어", "국제", "해외")):
            pillar, plabel, kum = "global", "선도적 세계인", 30
        else:
            pillar, plabel, kum = "practical", "실천적 사회인", 30
    return cat, pillar, plabel, kum


def parse_k2web_board(page_html: str, board: dict):
    """Extract articles from Konkuk K2Web notice tables."""
    items = []
    # Match table rows containing article links
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", page_html, flags=re.S | re.I)
    for row in rows:
        link_m = re.search(
            r'<a[^>]+href=["\']([^"\']*(?:artclView|subview\.do)[^"\']*)["\'][^>]*>(.*?)</a>',
            row,
            flags=re.S | re.I,
        )
        if not link_m:
            continue
        href = html.unescape(link_m.group(1)).strip()
        raw_title = re.sub(r"<[^>]+>", " ", link_m.group(2))
        title = re.sub(r"\s+", " ", html.unescape(raw_title)).strip()
        # Strip leading/trailing "새글" tags
        title = re.sub(r"새글", "", title).strip()
        if len(title) < 6:
            continue
        if not any(k.lower() in title.lower() for k in INCLUDE_KEYWORDS):
            continue

        date_m = re.search(r"(20\d{2})[.\-/](\d{2})[.\-/](\d{2})", row)
        if date_m:
            posted_dt = datetime.date(int(date_m.group(1)), int(date_m.group(2)), int(date_m.group(3)))
            # Keep notices posted within the last 120 days
            if (NOW_KST.date() - posted_dt).days > 120:
                continue
            deadline_dt = posted_dt + datetime.timedelta(days=21)
            posted_str = posted_dt.isoformat()
            deadline_str = max(deadline_dt, NOW_KST.date() + datetime.timedelta(days=5)).isoformat()
        else:
            posted_str = NOW_KST.date().isoformat()
            deadline_str = (NOW_KST.date() + datetime.timedelta(days=14)).isoformat()

        full_url = urllib.parse.urljoin(board["base"], href)
        cat, pillar, plabel, kum = classify_item(title, board["default_cat"])
        slug = re.sub(r"[^a-zA-Z0-9]+", "", href)[-14:] or str(abs(hash(title)) % 100000)

        items.append({
            "id": f"live_{slug}",
            "title": title,
            "org": board["org"],
            "category": cat,
            "deadline": deadline_str,
            "kum": kum,
            "pillar": pillar,
            "pillarLabel": plabel,
            "targetYears": [1, 2, 3, 4],
            "domains": ["eng", "sw", "biz", "bio", "hum", "soc", "custom"],
            "summary": f"{board['org']} 공식 공지({posted_str} 게시)에서 자동 수집된 프로그램입니다. 세부 신청 조건과 KUM 마일리지는 공지 원문을 확인하세요.",
            "url": full_url,
        })
        if len(items) >= 6:
            break
    return items


def main():
    out_path = "wein_data.json"
    existing = {}
    if os.path.exists(out_path):
        try:
            with open(out_path, "r", encoding="utf-8") as f:
                existing = json.load(f)
        except Exception:
            existing = {}

    collected = []
    seen_titles = set()
    for board in BOARDS:
        try:
            page = fetch_html(board["url"])
            found = parse_k2web_board(page, board)
            print(f"[{board['org']}] parsed {len(found)} items")
            for it in found:
                key = re.sub(r"\s+", "", it["title"]).lower()
                if key not in seen_titles:
                    seen_titles.add(key)
                    collected.append(it)
        except Exception as exc:
            print(f"[{board['org']}] fetch skipped ({exc})")

    # Keep previous items if network fetch yielded nothing
    if not collected and existing.get("items"):
        collected = existing["items"]

    payload = {
        "updated_at": NOW_KST.strftime("%Y-%m-%d %H:%M KST"),
        "source": "GitHub Actions (매일 08:00 KST 자동 수집 · WE人교육센터/심리상담센터/대학혁신지원사업단)",
        "items": collected[:15],
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Wrote {len(payload['items'])} items to {out_path}")


if __name__ == "__main__":
    main()

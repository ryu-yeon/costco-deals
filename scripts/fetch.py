#!/usr/bin/env python3
"""코스트코 코리아 '스페셜 할인' 목록을 수집해 카테고리별로 분류하고 docs/data.json 으로 저장한다.

분류 순서
  1) 할인 페이지 상단의 주차별 탭(SPO-FYxxPxWx-Food 등)에 속한 상품
  2) 탭에 없는 상품은 일반 카테고리 코드(cos_N.x.x)의 대분류로 보충
  3) 그래도 없으면 '기타'

표준 라이브러리만 사용한다.
"""
from __future__ import annotations

import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

BASE = "https://www.costco.co.kr"
API = BASE + "/rest/v2/korea/products/search"
SPO_PAGE = BASE + "/c/SpecialPriceOffers"
OUT = os.path.join(os.path.dirname(__file__), "..", "docs", "data.json")
KST = timezone(timedelta(hours=9))

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    ),
    "Accept-Language": "ko-KR,ko;q=0.9",
}

# 탭 코드 접미사 → 표시 이름 (페이지에서 이름을 못 읽었을 때 사용)
TAB_NAMES = {
    "Food": "식품",
    "DailyEssentials": "생필품",
    "HomeKitchen": "홈 & 키친",
    "Furniture": "가구",
    "Appliances": "전자제품",
    "BeautyHealth": "뷰티 & 헬스",
    "FashionJewerly": "패션 & 주얼리",
    "SportsOutdoor": "스포츠, 아웃도어 & 취미",
}
TAB_ORDER = list(TAB_NAMES)

# 일반 카테고리 대분류(cos_N) → 할인 탭 접미사
COS_TO_TAB = {
    "1": "Appliances",       # 디지털/TV/컴퓨터
    "14": "Appliances",      # 대형/생활가전
    "2": "Furniture",        # 가구/침구/인테리어
    "15": "HomeKitchen",     # 홈/키친
    "3": "DailyEssentials",  # 유아동/완구/반려동물용품
    "9": "DailyEssentials",  # 공구/생활/자동차
    "11": "DailyEssentials", # 문구/사무
    "4": "SportsOutdoor",    # 스포츠/헬스/캠핑
    "5": "SportsOutdoor",    # 파티오/정원/창고
    "6": "FashionJewerly",   # 의류/가방/잡화
    "7": "FashionJewerly",   # 보석/시계/액세서리
    "8": "BeautyHealth",     # 화장품/미용/제지
    "12": "BeautyHealth",    # 건강/영양제
    "10": "Food",            # 식품
}
OTHER = "기타"


def get(url: str, retries: int = 3) -> bytes:
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"요청 실패: {url} ({last})")


def search(category: str, query: str | None = None, page: int = 0, size: int = 100, fields: str = "FULL") -> dict:
    params = {
        "category": category,
        "pageSize": size,
        "currentPage": page,
        "fields": fields,
        "lang": "ko",
        "curr": "KRW",
    }
    if query:
        params["query"] = query
    data = get(API + "?" + urllib.parse.urlencode(params))
    time.sleep(0.3)
    return json.loads(data)


def search_all(category: str, query: str | None = None, fields: str = "FULL") -> list[dict]:
    out, page = [], 0
    while True:
        j = search(category, query, page, fields=fields)
        out.extend(j.get("products") or [])
        total_pages = (j.get("pagination") or {}).get("totalPages", 1)
        page += 1
        if page >= total_pages:
            return out


def discover_tabs() -> list[tuple[str, str, str]]:
    """할인 페이지에서 이번 주 탭 코드를 찾는다. [(code, suffix, name)]"""
    page = get(SPO_PAGE).decode("utf-8", "replace")
    found: dict[str, tuple[str, str, str]] = {}
    for m in re.finditer(r'href="[^"]*?/c/(SPO-[A-Za-z0-9]+-[A-Za-z]+)"[^>]*>(.*?)</a>', page, re.S):
        code = m.group(1)
        suffix = code.rsplit("-", 1)[-1]
        name = TAB_NAMES.get(suffix)
        if not name:  # 처음 보는 탭이면 링크 안의 글자를 이름으로 쓴다
            text = html.unescape(re.sub(r"<[^>]+>", " ", m.group(2)))
            name = " ".join(text.split())[:20] or suffix
        found.setdefault(code, (code, suffix, name))
    return sorted(found.values(), key=lambda t: TAB_ORDER.index(t[1]) if t[1] in TAB_ORDER else 99)


def image_url(p: dict) -> str | None:
    imgs = p.get("images") or []
    by_format = {i.get("format"): i for i in imgs}
    pick = next((by_format[f] for f in ("results-webp", "results", "product", "thumbnail") if f in by_format),
                imgs[0] if imgs else None)
    if not pick or not pick.get("url"):
        return None
    u = pick["url"]
    return u if u.startswith("http") else BASE + u


def to_item(p: dict) -> dict:
    base = (p.get("basePrice") or {}).get("value")
    price = (p.get("price") or {}).get("value")
    cd = p.get("couponDiscount") or {}
    disc = cd.get("discountValue")
    if not disc and base and price and base > price:
        disc = base - price
    if base and disc and (not price or price >= base):
        price = base - disc
    return {
        "code": p.get("code"),
        "name": p.get("name"),
        "en": p.get("englishName"),
        "base": base,
        "price": price,
        "discount": disc or 0,
        "pct": round(disc / base * 100) if base and disc else 0,
        "start": cd.get("discountStartDate") or p.get("discountStartDate"),
        "end": cd.get("discountEndDate") or p.get("discountEndDate"),
        "url": BASE + p["url"] if p.get("url", "").startswith("/") else p.get("url"),
        "img": image_url(p),
        "rating": p.get("averageRating"),
        "reviews": p.get("numberOfReviews"),
    }


def main() -> int:
    tabs = discover_tabs()
    print(f"이번 주 탭 {len(tabs)}개: {[t[0] for t in tabs]}")

    products = search_all("SpecialPriceOffers")
    print(f"전체 할인 상품 {len(products)}개")
    if not products:
        print("상품이 없어 종료합니다 (차단 또는 API 변경 의심).", file=sys.stderr)
        return 1

    tab_name = {t[1]: t[2] for t in tabs}
    category: dict[str, str] = {}
    sub: dict[str, str] = {}

    # 1) 주차별 탭
    for code, suffix, name in tabs:
        for p in search_all(code, fields="BASIC"):
            category.setdefault(p["code"], name)

    # 2) 일반 카테고리 코드로 보충 (탭에 없는 상품만 대상)
    head = search("SpecialPriceOffers", size=1)
    leaves = []
    for f in head.get("facets") or []:
        if f.get("name") == "category":
            for v in f.get("values") or []:
                leaf_code = v.get("code") or ((v.get("query") or {}).get("query") or {}).get("value", "").split(":")[-1]
                if leaf_code.startswith("cos_"):
                    leaves.append((leaf_code, v.get("name", "").replace("​", "")))
    missing = {p["code"] for p in products} - set(category)
    for leaf_code, leaf_name in leaves:
        if not missing:
            break
        for p in search_all("SpecialPriceOffers", ":relevance:category:" + leaf_code, fields="BASIC"):
            c = p["code"]
            sub.setdefault(c, leaf_name)
            if c in missing:
                top = leaf_code[4:].split(".")[0]
                suffix = COS_TO_TAB.get(top)
                category[c] = tab_name.get(suffix) or TAB_NAMES.get(suffix, OTHER)
                missing.discard(c)

    # 이전 데이터와 비교해 처음 본 날짜를 유지하고, 7일 이내면 신규로 표시
    today = datetime.now(KST).date().isoformat()
    first_seen: dict[tuple, str] = {}
    has_prev = False
    if os.path.exists(OUT):
        try:
            with open(OUT, encoding="utf-8") as f:
                prev = json.load(f)
            for i in prev.get("items", []):
                first_seen[(i["code"], i.get("start"))] = i.get("firstSeen", "")
            has_prev = bool(first_seen)
        except Exception:  # noqa: BLE001
            pass
    week_ago = (datetime.now(KST).date() - timedelta(days=7)).isoformat()

    items = []
    for p in products:
        it = to_item(p)
        it["category"] = category.get(it["code"], OTHER)
        it["sub"] = sub.get(it["code"])
        key = (it["code"], it["start"])
        # 첫 실행에서 본 상품은 날짜를 비워 두어 '신규'로 표시하지 않는다
        it["firstSeen"] = first_seen[key] if key in first_seen else (today if has_prev else "")
        it["isNew"] = it["firstSeen"] > week_ago
        items.append(it)

    cats = [t[2] for t in tabs]
    for c in sorted({i["category"] for i in items}):
        if c not in cats:
            cats.append(c)
    if OTHER in cats:
        cats.remove(OTHER)
        cats.append(OTHER)

    result = {
        "updatedAt": datetime.now(KST).isoformat(timespec="minutes"),
        "count": len(items),
        "categories": cats,
        "items": items,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=0)

    counts = {c: sum(1 for i in items if i["category"] == c) for c in cats}
    print("카테고리별:", counts)
    print("신규:", sum(i["isNew"] for i in items))
    return 0


if __name__ == "__main__":
    sys.exit(main())

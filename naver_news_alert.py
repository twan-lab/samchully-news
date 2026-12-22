"""
네이버 뉴스 키워드 알림 → 텔레그램 (NAVER API HUB 버전)
GitHub Actions에서 주기적으로 실행됩니다.
"""
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from email.utils import parsedate_to_datetime

# ── 설정 (GitHub Secrets / workflow env 에서 주입) ─────────────────
CLIENT_ID = os.environ["NAVER_CLIENT_ID"]
CLIENT_SECRET = os.environ["NAVER_CLIENT_SECRET"]
TG_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
TG_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

# 쉼표로 구분. 예: "삼천리,삼천리그룹,삼천리자전거"
KEYWORDS = [k.strip() for k in os.environ.get("KEYWORDS", "").split(",") if k.strip()]
# 제목/요약에 이 단어가 있으면 알림 제외. 예: "삼천리자전거"
EXCLUDE = [k.strip() for k in os.environ.get("EXCLUDE", "").split(",") if k.strip()]
# true면 키워드가 제목이나 요약에 실제로 들어간 기사만 알림 (연관 검색 잡음 제거)
STRICT = os.environ.get("STRICT_MATCH", "true").lower() == "true"

SEEN_FILE = "seen.json"
KEEP_SECONDS = 3 * 24 * 3600   # 3일 지난 기록은 정리
MAX_AGE_SECONDS = 24 * 3600    # 24시간보다 오래된 기사는 알림 안 함


def clean(text: str) -> str:
    """네이버 API가 붙이는 <b> 태그와 HTML 엔티티 제거"""
    return html.unescape(re.sub(r"<[^>]+>", "", text or "")).strip()


def search_news(query: str) -> list:
    params = urllib.parse.urlencode({"query": query, "display": 50, "sort": "date"})
    req = urllib.request.Request(
        f"https://naverapihub.apigw.ntruss.com/search/v1/news?{params}",
        headers={"X-NCP-APIGW-API-KEY-ID": CLIENT_ID, "X-NCP-APIGW-API-KEY": CLIENT_SECRET},
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r).get("items", [])


def send_telegram(text: str) -> None:
    data = urllib.parse.urlencode({
        "chat_id": TG_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": "false",
    }).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage", data=data)
    with urllib.request.urlopen(req, timeout=20) as r:
        r.read()
    time.sleep(1)  # 텔레그램 전송 제한 회피


def load_seen() -> dict | None:
    if not os.path.exists(SEEN_FILE):
        return None
    with open(SEEN_FILE, encoding="utf-8") as f:
        return json.load(f)


def save_seen(seen: dict) -> None:
    now = time.time()
    seen = {k: v for k, v in seen.items() if now - v < KEEP_SECONDS}
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(seen, f, ensure_ascii=False, indent=0)


def main() -> None:
    if not KEYWORDS:
        sys.exit("KEYWORDS 가 비어 있습니다.")

    seen = load_seen()
    first_run = seen is None
    seen = seen or {}
    now = time.time()
    new_articles = []

    for kw in KEYWORDS:
        for item in search_news(kw):
            key = item.get("originallink") or item.get("link")
            if not key or key in seen:
                continue
            seen[key] = now

            title, desc = clean(item.get("title")), clean(item.get("description"))
            body = f"{title} {desc}"
            if STRICT and kw.replace('"', "") not in body:
                continue
            if any(ex in body for ex in EXCLUDE):
                continue
            try:
                pub = parsedate_to_datetime(item["pubDate"])
                if now - pub.timestamp() > MAX_AGE_SECONDS:
                    continue
                pub_str = pub.strftime("%m/%d %H:%M")
            except Exception:
                pub_str = ""

            new_articles.append((kw, title, item.get("link") or key, pub_str))

    if first_run:
        # 첫 실행 때 기존 기사로 알림 폭탄이 오지 않도록 기록만 해둠
        send_telegram(f"✅ 뉴스 모니터링 시작\n키워드: {', '.join(KEYWORDS)}")
    else:
        for kw, title, link, pub_str in new_articles:
            send_telegram(
                f"📰 <b>[{html.escape(kw)}]</b> {html.escape(title)}\n"
                f"{pub_str}\n{html.escape(link)}"
            )

    save_seen(seen)
    print(f"new={0 if first_run else len(new_articles)}")


if __name__ == "__main__":
    main()

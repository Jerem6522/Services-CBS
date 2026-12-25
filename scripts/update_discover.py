import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
TIDES_URL = "https://maree.info/67"
EVENTS_URL = "https://www.perros-guirec.com/accueil/preparer-mon-sejour/sortir-et-bouger/animations/agenda/"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; CastelBeauSiteUpdater/1.0)"}

SKIP_WORDS = (
    "je séjourne",
    "j’habite",
    "j'habite",
    "séjourner",
    "hébergements",
    "locations de vacances",
    "chambres d'hôtes",
    "campings",
    "résidences de tourisme",
    "explorer",
    "destination thalasso",
)


def fetch_html(url: str) -> str:
    req = Request(url, headers=HEADERS)
    with urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", errors="replace")


def clean_detail(text: str, limit: int = 110) -> str:
    text = re.sub(r"\s+", " ", text).strip(" ·|-")
    if len(text) <= limit:
        return text or "Perros-Guirec / Ploumanac'h"
    cut = text[:limit].rsplit(" ", 1)[0]
    return (cut or text[:limit]).rstrip(" ·|-") + "…"


def parse_tides(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for tr in soup.select("table tr"):
        cells = [re.sub(r"\s+", " ", td.get_text(" ", strip=True)) for td in tr.select("th, td")]
        if len(cells) < 3:
            continue
        joined = " ".join(cells)
        coef_match = re.search(r"\b(\d{2,3})\b", cells[-1])
        if not coef_match:
            continue
        coef = int(coef_match.group(1))
        times = re.findall(r"\b\d{1,2}h\d{2}\b", joined)
        if len(times) >= 2:
            rows.append({
                "day": cells[0][:12],
                "high": " · ".join(times[:2]),
                "low": " · ".join(times[2:4]) if len(times) > 2 else "—",
                "coef": coef,
            })
        if len(rows) == 7:
            break
    return rows


def parse_events(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    items = []
    for card in soup.select("article, .event, .card, li"):
        title_el = card.find(["h2", "h3", "h4", "a"])
        text = re.sub(r"\s+", " ", card.get_text(" ", strip=True))
        if not title_el or len(text) < 20:
            continue
        title = re.sub(r"\s+", " ", title_el.get_text(" ", strip=True))
        low_title = title.lower()
        low_text = text.lower()
        if (
            len(title) < 5
            or len(title) > 100
            or any(w in low_title for w in SKIP_WORDS)
            or any(w in low_text for w in ("chambres d'hôtes", "résidences de tourisme"))
        ):
            continue
        day_match = re.search(
            r"\b(Lun|Mar|Mer|Jeu|Ven|Sam|Dim)(?:di)?(?:\s+\d{1,2})?\b",
            text,
            re.I,
        )
        day = day_match.group(0).capitalize() if day_match else "Semaine"
        raw_detail = text.replace(title, "", 1)
        detail = clean_detail(raw_detail)
        if not any(it["title"] == title for it in items):
            items.append({
                "day": day,
                "title": title,
                "detail": detail,
            })
        if len(items) == 7:
            break
    return items


def main() -> None:
    now_iso = datetime.now(timezone.utc).isoformat()

    tides_path = ROOT / "marees.json"
    try:
        tides_rows = parse_tides(fetch_html(TIDES_URL))
        if tides_rows:
            tides_path.write_text(
                json.dumps({"updatedAt": now_iso, "port": "Ploumanac'h (maree.info/67)", "rows": tides_rows}, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
    except Exception as exc:
        print(f"Avertissement marées : {exc}")

    events_path = ROOT / "animations.json"
    try:
        event_items = parse_events(fetch_html(EVENTS_URL))
        if event_items:
            events_path.write_text(
                json.dumps({"updatedAt": now_iso, "source": "perros-guirec.com", "items": event_items}, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
    except Exception as exc:
        print(f"Avertissement animations : {exc}")


if __name__ == "__main__":
    main()

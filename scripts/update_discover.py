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
    "hébergement insolite",
    "locations de vacances",
    "chambres d'hôtes",
    "campings",
    "résidences de tourisme",
    "explorer",
    "destination thalasso",
    "alamoureux",
    "shopping gourmand",
    "où boire un verre",
    "le casino",
    "cinéma",
    "les baladins",
    "petit train de la côte",
    "sept-îles",
    "sortir & bouger",
    "balades et randos",
    "tous vos loisirs",
    "richesses du patrimoine",
    "bien être",
)

DATE_PATTERN = re.compile(
    r"\b(?:Le\s+)?(?:Lundi|Mardi|Mercredi|Jeudi|Vendredi|Samedi|Dimanche)\s+\d{1,2}\s+"
    r"(?:Janvier|Février|Mars|Avril|Mai|Juin|Juillet|Août|Septembre|Octobre|Novembre|Décembre)"
    r"(?:\s+à\s+\d{1,2}:\d{2})?|\bDu\s+\d{1,2}\s+\w+\s+au\s+\d{1,2}\s+\w+\b",
    re.I,
)

CATEGORIES = (
    "ATELIERS / STAGES",
    "TRADITIONS ET FOLKLORE, FÊTES",
    "AUTRES EVÈNEMENTS",
    "AUTRES ÉVÉNEMENTS",
    "GASTRONOMIE",
    "CULTURELLE",
    "MUSIQUE",
    "CONCERT",
    "ANIMATION LOCALE",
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
    seen_titles = set()

    for node in soup.select("article, li, .event, .card, div"):
        raw_text = re.sub(r"\s+", " ", node.get_text(" ", strip=True))
        if len(raw_text) < 25 or len(raw_text) > 450:
            continue

        date_match = DATE_PATTERN.search(raw_text)
        cat_match = next((c for c in CATEGORIES if c in raw_text), None)
        if not date_match and not cat_match:
            continue

        cleaned = re.sub(r"\(s'ouvre dans un nouvel onglet\)", "", raw_text, flags=re.I)
        cleaned = re.sub(r"À partir de\s+\d+\s*€\s*Tarif plein", "", cleaned, flags=re.I)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()

        link_el = node.find("a")
        title = re.sub(r"\s+", " ", link_el.get_text(" ", strip=True)) if link_el else ""
        title = re.sub(r"\(s'ouvre dans un nouvel onglet\)", "", title, flags=re.I).strip()

        if not title or len(title) < 4 or title.lower() in SKIP_WORDS:
            remainder = cleaned
            if date_match:
                remainder = remainder.replace(date_match.group(0), "", 1)
            if cat_match:
                remainder = remainder.replace(cat_match, "", 1)
            title = clean_detail(remainder, limit=85)

        if not title or title.lower() in seen_titles or any(w in title.lower() for w in SKIP_WORDS):
            continue

        day_label = "Semaine"
        if date_match:
            parts = date_match.group(0).strip().split()
            day_name = parts[1][:3].capitalize() if parts[0].lower() == "le" and len(parts) > 1 else parts[0][:3].capitalize()
            day_num = next((p for p in parts if p.isdigit()), "")
            month_word = next((p[:3].capitalize() for p in parts if p.lower().startswith((
                "janv", "févr", "mars", "avr", "mai", "juin", "juil", "août", "sept", "oct", "nov", "déc"
            ))), "")
            day_label = " ".join(x for x in (day_name, day_num, month_word) if x) or "Semaine"

        detail_parts = []
        if date_match and "à" in date_match.group(0).lower():
            hour_part = date_match.group(0).lower().split("à", 1)[1].strip()
            detail_parts.append(hour_part)
        if cat_match:
            detail_parts.append(cat_match.capitalize())
        detail = clean_detail(" · ".join(detail_parts) or "Perros-Guirec", limit=110)

        seen_titles.add(title.lower())
        items.append({
            "day": day_label,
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

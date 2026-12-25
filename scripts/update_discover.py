from datetime import datetime, timezone
import json
from pathlib import Path
import re
from urllib.error import URLError
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup

EVENTS_URL = (
    "https://www.perros-guirec.com/accueil/preparer-mon-sejour/"
    "sortir-et-bouger/animations/agenda/"
)
TIDES_URL = (
    "https://www.perros-guirec.com/accueil/preparer-mon-sejour/"
    "sortir-et-bouger/marees-et-coefficients/"
)

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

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
    "toutes les animations et événements",
    "préparer mon séjour",
    "tout l’agenda",
    "tout l'agenda",
)

DATE_PATTERN = re.compile(
    r"\b(?:Le\s+)?(?:Lundi|Mardi|Mercredi|Jeudi|Vendredi|Samedi|Dimanche)\s+\d{1,2}\s+"
    r"(?:Janvier|Février|Mars|Avril|Mai|Juin|Juillet|Août|Septembre|Octobre|Novembre|Décembre)"
    r"(?:\s+\d{4})?(?:\s+à\s+\d{1,2}[:h]\d{0,2})?"
    r"|\b\d{1,2}\s+(?:janv\.?|févr\.?|mars|avr\.?|mai|juin|juil\.?|août|sept\.?|oct\.?|nov\.?|déc\.?|janvier|février|avril|juillet|septembre|octobre|novembre|décembre)\b"
    r"|\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b"
    r"|\bDu\s+\d{1,2}(?:\s+\w+)?\s+au\s+\d{1,2}(?:\s+\w+)?\b",
    re.I,
)

CATEGORIES = (
    "Atelier",
    "Balade",
    "Concert",
    "Conférence",
    "Exposition",
    "Festival",
    "Marché",
    "Spectacle",
    "Visite",
)


def fetch_html(url: str) -> str:
    req = Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
        },
    )
    try:
        with urlopen(req, timeout=20) as resp:
            raw = resp.read()
            charset = resp.headers.get_content_charset() or "utf-8"
            return raw.decode(charset, errors="replace")
    except (URLError, TimeoutError, OSError) as exc:
        print(f"Avertissement fetch_html ({url}) : {exc}")
        return ""


def build_listpage_url(base_url: str, page_num: int) -> str:
    parts = urlsplit(base_url)
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k != "listpage"
    ]
    if page_num > 1:
        query.append(("listpage", str(page_num)))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def clean_text(text: str, max_len: int) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip(" -|·•")
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len].rsplit(" ", 1)[0].strip(" -|·•")
    return cleaned


def is_skipped(text: str) -> bool:
    lowered = text.lower()
    return any(word in lowered for word in SKIP_WORDS)


def parse_events(html: str) -> list[dict[str, str]]:
    if not html:
        return []

    soup = BeautifulSoup(html, "html.parser")
    candidates = soup.find_all(["article", "li", "div", "a"])
    items: list[dict[str, str]] = []
    seen_titles: set[str] = set()

    for node in candidates:
        raw_text = re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()
        if not raw_text or len(raw_text) < 8 or len(raw_text) > 500:
            continue
        if is_skipped(raw_text):
            continue

        date_match = DATE_PATTERN.search(raw_text)
        cat_match = next((c for c in CATEGORIES if c.lower() in raw_text.lower()), None)
        if not date_match and not cat_match:
            continue

        heading = node.find(["h1", "h2", "h3", "h4", "strong"])
        title_source = heading.get_text(" ", strip=True) if heading else raw_text
        title = clean_text(title_source.split("©", 1)[0], 110)
        if not title or len(title) < 4 or is_skipped(title):
            continue

        key = title.lower()
        if key in seen_titles:
            continue
        seen_titles.add(key)

        day_label = (
            re.sub(r"\s+", " ", date_match.group(0)).strip()
            if date_match
            else (cat_match or "Semaine")
        )
        detail = clean_text(raw_text.replace(title_source, "", 1), 160)
        if not detail:
            detail = "Perros-Guirec"

        items.append(
            {
                "day": day_label,
                "title": title,
                "detail": detail,
            }
        )

    return items


def fetch_paginated_events(start_url: str, max_pages: int = 3) -> list[dict[str, str]]:
    all_items: list[dict[str, str]] = []
    seen_titles: set[str] = set()

    for page_num in range(1, max_pages + 1):
        page_url = build_listpage_url(start_url, page_num)
        html = fetch_html(page_url)
        print(f"Page {page_num} ({page_url}) : {len(html)} caractères")
        if not html:
            continue

        page_items = parse_events(html)
        added = 0
        for item in page_items:
            key = item["title"].lower()
            if key not in seen_titles:
                seen_titles.add(key)
                all_items.append(item)
                added += 1
        print(f"  -> Page {page_num} : {len(page_items)} brut(s), {added} nouveau(x)")

    return all_items


def select_weekly_schedule(
    items: list[dict[str, str]],
    max_days: int = 7,
    max_per_day: int = 2,
) -> list[dict[str, str]]:
    grouped: dict[str, list[dict[str, str]]] = {}

    for item in items:
        day_key = item["day"].strip() or "Semaine"
        if day_key not in grouped and len(grouped) >= max_days:
            continue
        day_list = grouped.setdefault(day_key, [])
        if len(day_list) < max_per_day:
            day_list.append(item)

    selected: list[dict[str, str]] = []
    for day_entries in grouped.values():
        selected.extend(day_entries)
    return selected


def parse_tides(html: str) -> list[dict[str, str]]:
    if not html:
        return []

    soup = BeautifulSoup(html, "html.parser")
    items: list[dict[str, str]] = []
    for row in soup.find_all("tr"):
        cells = [
            re.sub(r"\s+", " ", cell.get_text(" ", strip=True)).strip()
            for cell in row.find_all(["th", "td"])
        ]
        cells = [c for c in cells if c]
        if len(cells) >= 2:
            items.append(
                {
                    "day": cells[0][:40],
                    "title": cells[1][:100],
                    "detail": " | ".join(cells[2:])[:160] if len(cells) > 2 else "",
                }
            )
    return items[:20]


def write_payload(path: Path, payload: dict) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    now_iso = datetime.now(timezone.utc).isoformat()

    raw_events = fetch_paginated_events(EVENTS_URL, max_pages=3)
    print(f"Total événements uniques récupérés : {len(raw_events)}")

    event_items = select_weekly_schedule(raw_events, max_days=7, max_per_day=2)
    print(f"Événements retenus (max 2/jour sur 7 jours) : {len(event_items)}")

    if event_items:
        write_payload(
            repo_root / "animations.json",
            {
                "updatedAt": now_iso,
                "source": "perros-guirec.com",
                "items": event_items,
            },
        )
        print("animations.json mis à jour.")
    else:
        print("Avertissement animations : aucun événement détecté, animations.json inchangé.")

    tides_html = fetch_html(TIDES_URL)
    print(f"HTML marées reçu : {len(tides_html)} caractères")
    tide_items = parse_tides(tides_html)
    print(f"Nombre de lignes marées trouvées : {len(tide_items)}")

    if tide_items:
        write_payload(
            repo_root / "marees.json",
            {
                "updatedAt": now_iso,
                "source": "perros-guirec.com",
                "items": tide_items,
            },
        )
        print("marees.json mis à jour.")
    else:
        print("Avertissement marées : aucune donnée détectée, marees.json inchangé.")


if __name__ == "__main__":
    main()

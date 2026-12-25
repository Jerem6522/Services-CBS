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
            # Repli : retirer la date et la catégorie pour isoler le titre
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
            # Ex. "Le Samedi 26 Décembre à 18:00" -> "Sam 26 Déc"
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

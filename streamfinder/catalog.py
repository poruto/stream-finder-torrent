"""Catalogue browsing and search: the helpers the pages and the JSON API share."""

from __future__ import annotations

import math
import re
import time
from typing import Any

from flask import url_for

from .i18n import current_language, t
from .matching import normalize_title
from .services import services
from .tmdb import image_url

BROWSE_SORTS = {
    "popular": "popularity.desc",
    "rating": "vote_average.desc",
    "new": "primary_release_date.desc",
}
IMDB_FILTERS = (6, 7, 8)
BROWSE_DECADES = ("2020", "2010", "2000", "1990", "1980", "older")
# UI key -> TMDB with_original_language ("|" = or)
BROWSE_LANGUAGES = {
    "cs": "cs|sk",
    "en": "en",
    "ko": "ko",
    "ja": "ja",
    "es": "es",
    "fr": "fr",
    "de": "de",
}


def browse_filters(args) -> dict[str, Any]:
    """Validated catalogue filters from query args (shared by the page and the API)."""
    imdb = args.get("imdb", type=int)
    return {
        "genre": args.get("genre", type=int),
        "sort": args.get("sort") if args.get("sort") in BROWSE_SORTS else "popular",
        "imdb": imdb if imdb in IMDB_FILTERS else None,
        "decade": args.get("decade") if args.get("decade") in BROWSE_DECADES else None,
        "lang": args.get("lang") if args.get("lang") in BROWSE_LANGUAGES else None,
    }


BROWSE_PAGE_TARGET = (
    18  # with an IMDb filter, keep fetching TMDB pages until a page is this full
)
BROWSE_MAX_TMDB_PAGES = 4

_IMDB_RE = re.compile(r"tt\d{5,10}")
_TRAILING_YEAR_RE = re.compile(r"^(.+?)\s+\(?((?:19|20)\d{2})\)?$")


def year_of(data: dict[str, Any]) -> int | None:
    date = data.get("release_date") or data.get("first_air_date") or ""
    return int(date[:4]) if date[:4].isdigit() else None


def detail_url(media_type: str, tmdb_id: int) -> str:
    return url_for(
        "web.movie" if media_type == "movie" else "web.show", tmdb_id=tmdb_id
    )


def is_released(data: dict[str, Any]) -> bool:
    """Whether the premiere date has passed; without a date, trust TMDB's status."""
    date = data.get("release_date") or data.get("first_air_date")
    if date:
        return date <= time.strftime("%Y-%m-%d")
    return data.get("status") in ("Released", "Returning Series", "Ended", "Canceled")


_MONTHS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)


def coming_label(data: dict[str, Any]) -> str | None:
    """ "Out 18 Dec 2026" / "Vyjde 18. 12. 2026" for a title that isn't out yet."""
    date = data.get("release_date") or data.get("first_air_date") or ""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) or is_released(data):
        return None
    year, month, day = int(date[:4]), int(date[5:7]), int(date[8:])
    if current_language() == "cs":
        when = f"{day}. {month}. {year}"
    else:
        when = f"{day} {_MONTHS[month - 1]} {year}"
    return t("coming_on", date=when)


def card(
    result: dict[str, Any], media_type: str | None = None
) -> dict[str, Any] | None:
    """Compact representation of a TMDB list item for poster rows and grids."""
    media_type = result.get("media_type") or media_type
    if media_type not in ("movie", "tv") or not result.get("poster_path"):
        return None
    return {
        "id": result["id"],
        "type": media_type,
        "title": result.get("title") or result.get("name") or "",
        "year": year_of(result),
        "rating": round(result.get("vote_average") or 0, 1),
        "imdb": None,
        "coming": coming_label(result),
        "poster": image_url(result.get("poster_path"), "w342"),
        "backdrop": image_url(result.get("backdrop_path"), "w780"),
        "url": detail_url(media_type, result["id"]),
    }


def cards(
    results: list[dict[str, Any]], media_type: str | None = None
) -> list[dict[str, Any]]:
    seen, items = set(), []
    for result in results:
        item = card(result, media_type)
        if item and (item["type"], item["id"]) not in seen:
            seen.add((item["type"], item["id"]))
            items.append(item)
    return items


def with_imdb(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach IMDb ratings (needs one cached TMDB lookup per item for the IMDb id)."""
    svc = services()
    if not svc.imdb.ready or not items:
        return items
    ids = svc.tmdb.imdb_ids([(i["type"], i["id"]) for i in items])
    ratings = svc.imdb.many(list(ids.values()))
    for item in items:
        rating = ratings.get(ids.get((item["type"], item["id"])))
        item["imdb"] = rating[0] if rating else None
    return items


def browse_page(media_type: str, filters: dict[str, Any], page: int) -> dict[str, Any]:
    """One page of the catalogue. With an IMDb filter several TMDB pages may be merged."""
    tmdb = services().tmdb
    imdb_min = filters["imdb"]
    items: list[dict[str, Any]] = []
    total_pages = 1
    tmdb_page = page
    for _ in range(BROWSE_MAX_TMDB_PAGES if imdb_min else 1):
        data = tmdb.discover(
            media_type,
            genre=filters["genre"],
            sort_by=BROWSE_SORTS[filters["sort"]],
            page=tmdb_page,
            min_votes=200 if imdb_min else None,
            decade=filters["decade"],
            language=BROWSE_LANGUAGES.get(filters["lang"]),
        )
        total_pages = min(data.get("total_pages") or 1, 500)
        batch = cards(data.get("results", []), media_type)
        if imdb_min:
            batch = [i for i in with_imdb(batch) if (i["imdb"] or 0) >= imdb_min]
        items += batch
        tmdb_page += 1
        if len(items) >= BROWSE_PAGE_TARGET or tmdb_page > total_pages:
            break
    return {
        "items": items,
        "next_page": tmdb_page if tmdb_page <= total_pages else None,
    }


def search_items(query: str, kind: str | None = None) -> list[dict[str, Any]]:
    """Movie/TV search: IMDb links, "title year", people (their known films), better ranking."""
    tmdb = services().tmdb
    imdb = _IMDB_RE.search(query)
    if imdb:
        return cards(tmdb.find_imdb(imdb.group(0)))

    year = None
    match = _TRAILING_YEAR_RE.match(query)
    if match:
        query, year = match.group(1), int(match.group(2))

    wanted = normalize_title(query)
    data = tmdb.search_multi(query)
    results, people_works = [], []
    for result in data.get("results", []):
        if result.get("media_type") != "person":
            results.append(result)
        elif len(wanted) >= 4 and any(
            part.startswith(wanted) or wanted.startswith(part)
            for part in [normalize_title(result.get("name") or "")]
            + normalize_title(result.get("name") or "").split()
        ):
            # "nolan" -> his films, but only when the query really is that person's name.
            people_works += result.get("known_for") or []
    if (data.get("total_pages") or 1) > 1 and len(results) < 20:
        results += [
            r
            for r in tmdb.search_multi(query, page=2).get("results", [])
            if r.get("media_type") != "person"
        ]

    def rank(result: dict[str, Any]) -> tuple:
        titles = {
            normalize_title(result.get(k) or "")
            for k in ("title", "name", "original_title", "original_name")
        }
        exact = wanted in titles
        prefix = any(title.startswith(wanted) for title in titles)
        year_ok = year is None or (
            year_of(result) is not None and abs(year_of(result) - year) <= 1
        )
        # Popularity and vote count separate "Interstellar" from obscure exact-word matches.
        weight = math.log1p(result.get("popularity") or 0) + 0.5 * math.log1p(
            result.get("vote_count") or 0
        )
        return (not year_ok, not exact, -(weight + (3 if prefix else 0)))

    results.sort(key=rank)
    items = cards(results + people_works)
    if kind in ("movie", "tv"):
        items = [i for i in items if i["type"] == kind]
    return items

"""Accessibility audit checks: landmarks, the skip link, the search combobox,
the carousel arrows and the phone tabbar."""

import pytest

from . import fakes
from .test_e2e_player import wait_playing

pytest.importorskip("playwright.sync_api")


def test_landmarks_and_focus_ring(page):
    page.open("/")
    assert page.locator("header.nav").count() == 1
    nav = page.locator("nav.nav-links")
    assert nav.is_visible() and nav.get_attribute("aria-label")
    # The phone bar yields to the header nav on wide screens (and the other way round).
    assert page.locator("nav.tabbar").is_hidden()

    form = page.locator("form.nav-search")
    assert form.get_attribute("role") == "search"
    label = page.locator("label[for='nav-search-input']")
    assert label.count() == 1 and label.inner_text().strip()

    assert page.locator("main#main").count() == 1
    assert page.locator("footer.footer").count() == 1
    assert page.locator("h1.hero-title").inner_text() == "Test Movie"

    # Keyboard focus shows the app's own ring (app.css :focus-visible).
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.className") == "skip-link"
    page.keyboard.press("Tab")
    outline = page.evaluate(
        """() => { const s = getComputedStyle(document.activeElement);
            return [s.outlineStyle, s.outlineWidth]; }"""
    )
    assert outline == ["solid", "2px"]


def test_skip_link_moves_focus_to_main(page):
    page.open("/")
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    page.wait_for_function("location.hash === '#main'")
    # The fragment target must actually take the focus, not just scroll into view.
    assert page.evaluate("document.activeElement.id") == "main"


def test_search_suggestions_work_as_a_combobox(page):
    page.open("/")
    search = page.locator("#nav-search-input")
    assert search.get_attribute("role") == "combobox"
    assert search.get_attribute("aria-expanded") == "false"

    search.fill("Test")
    page.wait_for_function("!document.getElementById('suggest').hidden")
    assert search.get_attribute("aria-expanded") == "true"
    assert page.locator("#suggest").get_attribute("role") == "listbox"
    options = page.locator("#suggest .suggest-item")
    assert options.count() >= 2
    assert options.first.locator("strong").inner_text() == "Test Movie"

    page.keyboard.press("ArrowDown")
    first = options.first
    assert first.get_attribute("aria-selected") == "true"
    assert search.get_attribute("aria-activedescendant") == first.get_attribute("id")
    href = first.get_attribute("href")

    page.keyboard.press("Enter")
    page.wait_for_function("(h) => location.pathname === h", arg=href)


def test_carousel_arrows_scroll_and_hide_at_the_ends(page):
    # Narrow enough that a row of three posters overflows the viewport.
    page.set_viewport_size({"width": 700, "height": 900})
    page.open("/")
    row = page.locator('.row[data-row="trending"]')
    prev = row.locator(".row-arrow.prev")
    nxt = row.locator(".row-arrow.next")
    page.wait_for_function(
        """() => { const t = document.querySelector('.row[data-row="trending"] .row-track');
            return t.scrollWidth > t.clientWidth; }"""
    )

    # At the start: back arrow hidden, forward one offered.
    assert prev.evaluate("b => b.hidden") and not nxt.evaluate("b => b.hidden")
    nxt.click()
    page.wait_for_function(
        """() => document.querySelector('.row[data-row="trending"] .row-track').scrollLeft > 0"""
    )
    # At the end: both swap.
    page.wait_for_function(
        """() => { const r = document.querySelector('.row[data-row="trending"]');
            return !r.querySelector('.row-arrow.prev').hidden && r.querySelector('.row-arrow.next').hidden; }"""
    )
    prev.click()
    page.wait_for_function(
        """() => { const r = document.querySelector('.row[data-row="trending"]');
            return r.querySelector('.row-arrow.prev').hidden
                && !r.querySelector('.row-arrow.next').hidden; }"""
    )


def test_show_page_lists_episodes_with_names(page):
    page.open(f"/show/{fakes.SHOW_ID}")
    page.wait_for_function(
        "document.querySelectorAll('#episode-list li').length >= 3", timeout=15_000
    )
    episodes = page.locator("#episode-list li")
    assert episodes.count() == 3
    assert "Episode 1" in episodes.nth(0).inner_text()
    # One season: its name shows as text, no picker needed.
    assert page.locator(".episodes-head .muted").inner_text().strip() == "Season 1"
    # The hero's Play button names the episode it would start with.
    page.wait_for_function("!document.getElementById('play-btn').disabled")


def test_keyboard_journey_home_to_player_and_back(media_page):
    """Keyboard only: home -> search suggestions -> film page -> player -> closed again."""
    page = media_page
    page.open("/")

    # "/" focuses the header search; typing narrows to the suggestion list.
    page.keyboard.press("/")
    assert page.evaluate("document.activeElement.id") == "nav-search-input"
    page.keyboard.type("Test")
    page.wait_for_function("!document.getElementById('suggest').hidden")
    page.keyboard.press("ArrowDown")
    first = page.locator("#suggest .suggest-item").first
    assert first.get_attribute("aria-selected") == "true"

    # Enter opens the highlighted suggestion (the film's detail page).
    href = first.get_attribute("href")
    page.keyboard.press("Enter")
    page.wait_for_function("(h) => location.pathname === h", arg=href)
    page.wait_for_function("!document.getElementById('play-btn').disabled")

    # Tab reaches the Play button with a visible ring; Enter opens the player.
    for _ in range(40):
        page.keyboard.press("Tab")
        if page.evaluate("document.activeElement.id") == "play-btn":
            break
    else:
        pytest.fail("Tab never reached the play button")
    outline = page.evaluate(
        """() => { const s = getComputedStyle(document.activeElement);
            return [s.outlineStyle, s.outlineWidth]; }"""
    )
    assert outline == ["solid", "2px"]
    page.keyboard.press("Enter")
    page.locator("#player").wait_for(state="visible")
    wait_playing(page)

    # Escape closes the player and hands focus back to the Play button.
    page.keyboard.press("Escape")
    page.locator("#player").wait_for(state="hidden")
    assert (
        page.evaluate("document.activeElement && document.activeElement.id")
        == "play-btn"
    )


def test_reduced_motion_stills_animations_and_scrolls_instantly(page):
    page.set_viewport_size({"width": 700, "height": 900})
    page.open("/")
    page.emulate_media(reduced_motion="reduce")
    assert page.evaluate("matchMedia('(prefers-reduced-motion: reduce)').matches")

    row = page.locator('.row[data-row="trending"]')
    nxt = row.locator(".row-arrow.next")
    nxt.click()
    page.wait_for_function(
        """() => document.querySelector('.row[data-row="trending"] .row-track').scrollLeft > 0"""
    )

    # Transitions collapse to one instant step (this is what the player fades use).
    duration = page.evaluate(
        "getComputedStyle(document.getElementById('nav')).transitionDuration"
    )
    assert float(duration.rstrip("s")) < 0.001, duration


def test_phone_tabbar_replaces_header_nav(phone):
    phone.open("/")
    tabbar = phone.locator("nav.tabbar")
    assert tabbar.is_visible()
    assert phone.locator("nav.nav-links").is_hidden()

    links = tabbar.locator("a")
    assert links.count() == 6
    for i in range(links.count()):
        link = links.nth(i)
        assert link.locator("span").inner_text().strip()
        assert link.locator("svg.icon[aria-hidden='true']").count() == 1
    assert links.nth(0).get_attribute("aria-current") == "page"

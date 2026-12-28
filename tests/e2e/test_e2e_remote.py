"""The TV remote (static/js/remote.js): the whole app with arrows, OK and Back only."""

import pytest

from . import fakes
from .conftest import _check_console, _new_page
from .test_e2e_player import start_movie, start_show

pytest.importorskip("playwright.sync_api")

FOCUS = """() => { const e = document.activeElement;
    return e.id || e.getAttribute('href') || e.name || e.className || e.tagName; }"""
# Every control the arrows can get to, from where the page starts.
CRAWL = """() => {
    const press = (key) => document.activeElement.dispatchEvent(
        new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
    const seen = new Set([document.activeElement]);
    const queue = [document.activeElement];
    while (queue.length) {
        const from = queue.shift();
        for (const key of ['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight']) {
            from.focus({ preventScroll: true });
            // A made-up key press moves no caret: put it where the arrow leaves the field.
            if (from.type === 'search') from.setSelectionRange(...(key === 'ArrowLeft' ? [0, 0] : [99, 99]));
            press(key);
            const to = document.activeElement;
            if (!seen.has(to)) { seen.add(to); queue.push(to); }
        }
    }
    const skipped = '.row-arrow, .wide-remove, .skip-link, a[target=_blank]:not(.btn)';
    return [...document.querySelectorAll('a[href], button, select, summary, input:not([type=hidden])')]
        .filter(e => !e.disabled && !e.matches(skipped) && !e.closest('[inert]')
            && e.checkVisibility({ visibilityProperty: true }) && !seen.has(e))
        .map(e => e.outerHTML.slice(0, 120));
}"""


@pytest.fixture
def tv(browser, base_url, request):
    context, page = _new_page(
        browser,
        base_url,
        request,
        viewport={"width": 960, "height": 540},  # a 1080p TV at Android's density
        user_agent="Mozilla/5.0 (Linux; Android 14) Chrome/143.0 StreamFinderTV",
        reduced_motion="reduce",
    )
    yield page
    try:
        _check_console(request, page)
    finally:
        context.close()


def focused(page):
    return page.evaluate(FOCUS)


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/movies",
        "/shows",
        "/calendar",
        "/search?q=test",
        f"/movie/{fakes.MOVIE_ID}",
        f"/show/{fakes.SHOW_ID}",
        "/settings",
        "/status",
    ],
)
def test_arrows_reach_every_control(tv, path):
    tv.login_admin()
    tv.open(path)
    tv.wait_for_load_state("networkidle")
    assert focused(tv) != "BODY"
    assert tv.evaluate(CRAWL) == []


def test_home_moves_between_hero_rows_and_header(tv):
    tv.open("/")
    assert "play=1" in focused(tv)
    tv.keyboard.press("ArrowDown")
    first = tv.evaluate("document.activeElement.className")
    assert "poster" in first
    tv.keyboard.press("ArrowUp")
    assert tv.evaluate("document.activeElement.className").startswith("btn")
    tv.keyboard.press("ArrowUp")
    assert tv.evaluate("!!document.activeElement.closest('.nav')")
    assert tv.evaluate("SF.back()") == "exit"


def test_back_returns_to_the_same_poster(tv):
    tv.open("/")
    tv.keyboard.press("ArrowDown")
    tv.keyboard.press("ArrowDown")
    poster = focused(tv)
    tv.keyboard.press("Enter")
    tv.wait_for_url("**" + poster)
    tv.wait_for_load_state("load")
    assert tv.evaluate("SF.back()") is False
    tv.go_back(wait_until="load")
    tv.wait_for_function(f"({FOCUS})() === {poster!r}")


def test_held_arrow_is_throttled_and_held_ok_counts_once(tv):
    tv.open("/settings")
    moves = tv.evaluate(
        """() => { let n = 0; document.addEventListener('focusin', () => n++);
        for (let i = 0; i < 40; i++) document.activeElement.dispatchEvent(new KeyboardEvent(
            'keydown', { key: 'ArrowDown', repeat: i > 0, bubbles: true, cancelable: true }));
        return n; }"""
    )
    assert 1 <= moves <= 5
    box = tv.locator("input[name=autoNext]")
    box.focus()
    before = box.is_checked()
    tv.keyboard.down("Enter")
    for _ in range(4):
        tv.keyboard.down("Enter")  # auto-repeat
    tv.keyboard.up("Enter")
    assert box.is_checked() is not before


def test_text_field_with_the_remote(tv):
    tv.open("/")
    field = tv.locator("#nav-search-input")
    tv.locator(".nav-links a").last.focus()
    # The keyboard is off while the arrows bring the focus in, then OK may open it.
    arrived = tv.evaluate(
        """() => { document.activeElement.dispatchEvent(new KeyboardEvent('keydown',
            { key: 'ArrowRight', bubbles: true, cancelable: true }));
        return [document.activeElement.id, document.activeElement.getAttribute('inputmode')]; }"""
    )
    assert arrived == ["nav-search-input", "none"]
    tv.wait_for_function("!document.activeElement.hasAttribute('inputmode')")
    tv.keyboard.type("test")
    tv.locator("#suggest .suggest-item").first.wait_for(state="visible")
    tv.keyboard.press("ArrowDown")
    assert tv.evaluate("document.activeElement.className") == "suggest-item"
    tv.keyboard.press("ArrowUp")
    assert focused(tv) == "nav-search-input"
    assert tv.evaluate("SF.back()") is True
    tv.locator("#suggest").wait_for(state="hidden")
    # Left moves the caret; past the last letter Right leaves the field.
    tv.keyboard.press("ArrowLeft")
    assert field.evaluate("e => e.selectionStart") == 3
    tv.keyboard.press("ArrowRight")
    assert focused(tv) == "nav-search-input"
    tv.keyboard.press("ArrowRight")
    assert focused(tv) != "nav-search-input"


def test_versions_sheet_and_back(tv):
    tv.open(f"/movie/{fakes.MOVIE_ID}")
    tv.locator("#versions-btn").focus()
    tv.keyboard.press("Enter")
    tv.wait_for_function("document.activeElement.matches('#versions .btn-play')")
    tv.keyboard.press("ArrowUp")
    assert tv.evaluate("!!document.activeElement.closest('#versions')")
    assert tv.evaluate("SF.back()") is True
    tv.locator("#versions").wait_for(state="hidden")
    assert focused(tv) == "versions-btn"


def test_player_with_the_remote(tv, h264):
    if not h264:
        pytest.skip("this Chromium build can't play H.264/AAC")
    page = tv
    start_movie(page)
    paused = "document.getElementById('video').paused"
    page.wait_for_function(f"!{paused}")
    assert focused(page) == "player"
    page.keyboard.press("Enter")
    page.wait_for_function(paused)
    page.keyboard.press("MediaPlayPause")
    page.wait_for_function(f"!{paused}")

    # Quick skips end up in one seek.
    page.evaluate(
        "() => { window.seeks = 0; document.getElementById('video').addEventListener('seeking', () => window.seeks++); }"
    )
    for _ in range(3):
        page.keyboard.press("ArrowRight")
    page.wait_for_function("window.seeks > 0")
    page.wait_for_timeout(600)
    assert page.evaluate("window.seeks") == 1

    # The skips reached the end of the short test video; controls only fade while playing.
    page.evaluate(
        "() => { const v = document.getElementById('video'); v.currentTime = 0; v.loop = true; return v.play(); }"
    )

    # Down to the buttons, the subtitles menu with its list, Back layer by layer.
    page.keyboard.press("ArrowDown")
    assert focused(page) == "ctl-play"
    for _ in range(12):
        if focused(page) == "subs-btn":
            break
        page.keyboard.press("ArrowRight")
    page.keyboard.press("Enter")
    page.wait_for_function("document.activeElement.matches('.subs-option')")
    page.keyboard.press("ArrowDown")
    assert page.evaluate("!!document.activeElement.closest('#subs-menu')")
    assert page.evaluate("SF.back()") is True
    page.locator("#subs-menu").wait_for(state="hidden")
    page.wait_for_function("document.activeElement.id === 'subs-btn'")

    # Faded controls give the focus back to the video.
    page.wait_for_function("document.activeElement.id === 'player'", timeout=10_000)
    assert page.evaluate("SF.back()") is True
    page.locator("#player").wait_for(state="hidden")


def test_episodes_menu_with_the_remote(tv, h264):
    if not h264:
        pytest.skip("this Chromium build can't play H.264/AAC")
    start_show(tv)
    tv.locator("#episodes-btn").focus()
    tv.keyboard.press("Enter")
    tv.wait_for_function("!!document.activeElement.closest('#episodes-menu')")
    tv.keyboard.press("ArrowDown")
    assert tv.evaluate("!!document.activeElement.closest('#episodes-menu')")

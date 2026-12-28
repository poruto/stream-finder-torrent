"""A rate-limited mirror (429) must not surface: the next mirror answers, gets promoted
and the search results reach the player with no error toast."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from streamfinder.torrents.providers import YTSProvider

from . import fakes
from .test_e2e_player import start_movie, wait_playing

pytest.importorskip("playwright.sync_api")


def _serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


class BusyMirror(BaseHTTPRequestHandler):
    """The index that rate-limits: every answer is a 429."""

    calls = 0

    def log_message(self, *args):
        pass

    def do_GET(self):
        type(self).calls += 1
        self.send_response(429)
        self.send_header("Content-Length", "0")
        self.end_headers()


class GoodMirror(BaseHTTPRequestHandler):
    """A YTS-shaped JSON answer for any query."""

    calls = 0
    payload = {}  # set by the test once fakes are imported

    def log_message(self, *args):
        pass

    def do_GET(self):
        type(self).calls += 1
        body = json.dumps(self.payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def test_provider_failover_and_mirror_promotion(media_page, app_server):
    BusyMirror.calls = GoodMirror.calls = 0
    busy = _serve(BusyMirror)
    good = _serve(GoodMirror)
    good_url = f"http://127.0.0.1:{good.server_port}"
    provider = YTSProvider(
        [f"http://127.0.0.1:{busy.server_port}", good_url], timeout=5
    )
    GoodMirror.payload = {
        "data": {
            "movie_count": 1,
            "movies": [
                {
                    "title": "Test Movie",
                    "year": 2020,
                    "imdb_code": "",
                    "torrents": [
                        {
                            "hash": fakes.MOVIE_HASH,
                            "quality": "1080p",
                            "type": "web",
                            "video_codec": "x264",
                            "seeds": 150,
                            "peers": 10,
                            "size_bytes": 1_500_000_000,
                        }
                    ],
                }
            ],
        }
    }

    svc = app_server["services"]
    svc.torrents.providers = [provider]
    svc.torrents.clear_cache()

    page = media_page
    start_movie(page)
    wait_playing(page)

    # The 429 mirror was asked (and retried once), the healthy one answered.
    assert BusyMirror.calls >= 1 and GoodMirror.calls >= 1
    # The working mirror moved to the front for the next search.
    assert provider.mirrors[0] == good_url and len(provider.mirrors) == 2

    # Results reach the player: the versions sheet lists the YTS release...
    page.locator("#player-versions").click()
    page.locator("#versions .sheet-panel").wait_for(state="visible")
    assert page.locator("#versions-picks .pick").count() >= 1
    sheet = page.locator("#versions").inner_text()
    assert "Test Movie" in sheet and "1080p" in sheet
    # ...and nothing about the transient failure is shouted at the viewer.
    assert page.locator("#player-toast").is_hidden()
    assert page.locator("#player-message").is_hidden()

    # A second search still works and keeps using the promoted order.
    page.locator("#versions .sheet-head [data-close]").click()
    page.locator("#versions").wait_for(state="hidden")
    page.locator("#player-versions").click()
    page.locator("#versions-picks .pick").first.wait_for(state="visible")
    assert provider.mirrors[0] == good_url

    busy.shutdown()
    good.shutdown()

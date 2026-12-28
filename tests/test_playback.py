"""Playback API through the Flask test client: search query building, /play retries, transcoding."""

import time

import pytest
import requests

from streamfinder import auth, config, create_app, shared
from streamfinder.playback import search_query
from streamfinder.torrserver import TorrentFile, TorrServerError
from streamfinder.transcode import ProbeResult, TranscoderBusy

HASH = "08ada5a7a6183aae1e09d831df6748d566095a10"

MOVIE = {
    "id": 438631,
    "title": "Duna",
    "original_title": "Dune",
    "english_title": "Dune",
    "czech_title": "Duna",
    "release_date": "2021-09-15",
    "runtime": 155,
    "imdb_id": "tt1160419",
}

SHOW = {
    "id": 1399,
    "name": "Hra o trůny",
    "original_name": "Game of Thrones",
    "english_title": "Game of Thrones",
    "czech_title": "Hra o trůny",
    "first_air_date": "2011-04-17",
    "episode_run_time": [60],
    "origin_country": ["US"],
    "number_of_episodes": 73,
    "seasons": [
        {"season_number": 0, "episode_count": 2},
        {"season_number": 1, "episode_count": 10},
        {"season_number": 2, "episode_count": 10},
        {"season_number": 9, "episode_count": 0},
    ],
}

MAIN = TorrentFile(1, "Dune.2021.1080p.WEB-DL.x264.mkv", 3_000_000_000)
MINI = TorrentFile(2, "Dune.2021.720p.WEB-DL.x264.mkv", 500_000_000)


class FakeTMDB:
    def __init__(self):
        self.namesake = False

    def details(self, media_type, tmdb_id):
        return dict(MOVIE if media_type == "movie" else SHOW)

    def has_namesake(self, media_type, tmdb_id, titles):
        return self.namesake


class FakeTorrsrv:
    """TorrServerClient stand-in: queued file lists, one batch per files() call."""

    def __init__(self, *batches):
        self.batches = list(batches) or [[]]
        self.calls = 0
        self.dropped = []
        self.preloaded = []
        self.status = {}
        self.fail_drop = False

    def add(self, magnet, title="", poster=""):
        return HASH

    def files(self, info_hash, wait=0):
        batch = self.batches[min(self.calls, len(self.batches) - 1)]
        self.calls += 1
        return list(batch)

    def file(self, info_hash, index, wait=0):
        for batch in self.batches:
            for f in batch:
                if f.index == index:
                    return f
        return None

    def get(self, info_hash):
        return dict(self.status)

    def drop(self, info_hash):
        if self.fail_drop:
            raise TorrServerError("offline", "offline")
        self.dropped.append(info_hash)

    def preload(self, info_hash, file):
        self.preloaded.append(file.index)

    def stream_url(self, info_hash, file, base_url=None):
        base = (base_url or "http://srv").rstrip("/")
        return f"{base}/stream/{file.name}?link={info_hash}&index={file.index}&play"


class FakeTranscoder:
    def __init__(self, ok=True):
        self.ok = ok
        self.fail_probe = False
        self.fail_keyframe = False

    @property
    def available(self):
        return self.ok

    def probe(self, url):
        if self.fail_probe:
            raise RuntimeError("ffprobe timed out")
        return ProbeResult(
            duration=100.0,
            container="matroska",
            video_codec="hevc",
            audio=[],
            start_time=0.0,
            fps=24.0,
        )

    def keyframe_at(self, url, position):
        if self.fail_keyframe:
            raise RuntimeError("no keyframe index")
        return 12.5

    def stream(self, url, start, track, copy_audio=False, video_codec=None, viewer=""):
        yield b"fmp4"
        yield b"data"


@pytest.fixture
def app(tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        raise requests.ConnectionError("network disabled in tests")

    monkeypatch.setattr(requests.Session, "send", refuse)
    for key in config.EDITABLE_KEYS + ("ADMIN_USERNAME", "ADMIN_PASSWORD_HASH"):
        monkeypatch.delenv(key, raising=False)
        monkeypatch.setattr(config, key, "")
    monkeypatch.setattr(config, "TMDB_API_KEY", "test-key")
    monkeypatch.setattr(config, "TRANSCRIBE_ENABLED", "false")
    monkeypatch.setattr(config, "SETTINGS_FILE", str(tmp_path / "settings.env"))
    monkeypatch.setattr(config, "SUBTITLE_CACHE_DIR", str(tmp_path / "subtitles"))
    monkeypatch.setattr(config, "IMDB_DB_PATH", str(tmp_path / "imdb.sqlite"))
    monkeypatch.setattr(config, "TORRSERVER_URL", "http://127.0.0.1:8090")
    monkeypatch.setattr(config, "TORRSERVER_PUBLIC_URL", "")
    monkeypatch.setattr(shared, "PATH", str(tmp_path / "shared.json"))
    monkeypatch.setattr(auth.time, "sleep", lambda _: None)
    auth._failures.clear()
    app = create_app(testing=True)
    svc = app.extensions["streamfinder"]
    svc.tmdb = FakeTMDB()
    monkeypatch.setattr(svc.torrserver, "is_online", lambda: False)
    yield app
    svc.torrents._pool.shutdown(wait=False, cancel_futures=True)
    auth._failures.clear()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def svc(app):
    return app.extensions["streamfinder"]


# -- search query -----------------------------------------------------------------------------


def test_free_text_search_query(app):
    with app.app_context():
        q = search_query(
            {"query": "  big buck bunny ", "quality": "1080", "czech": True}
        )
    assert q.free_text and q.title == "big buck bunny"
    assert q.titles == ["big buck bunny"]
    assert q.media_type == "movie" and q.quality == 1080 and q.czech
    assert not q.saver and q.season is None and q.episode is None


def test_movie_search_query(app):
    with app.app_context():
        q = search_query({"tmdb_id": 438631})
    assert q.title == "Dune" and q.imdb_id == "tt1160419" and q.year == 2021
    assert q.runtime == 155 and "Dune" in q.titles
    assert q.local_titles == ["Duna"]  # the Czech title travels along for CZ releases
    assert q.season_episodes == {} and q.total_episodes is None
    assert q.countries == [] and not q.ambiguous and not q.free_text


def test_show_search_query_carries_season_counts(app):
    with app.app_context():
        q = search_query({"tmdb_id": 1399, "media_type": "tv"})
    assert q.title == "Game of Thrones" and q.year == 2011
    assert q.runtime == 60  # falls back to the first episode length
    assert q.season_episodes == {0: 2, 1: 10, 2: 10, 9: 0}
    assert q.total_episodes == 73 and q.countries == ["US"]
    assert q.local_titles == ["Hra o truny"]  # diacritics stripped like releases have


def test_body_overrides_beat_tmdb(app):
    with app.app_context():
        q = search_query(
            {
                "tmdb_id": 1399,
                "runtime": 55,
                "season": 2,
                "episode": 3,
                "quality": 2160,
            }
        )
    assert q.runtime == 55 and q.season == 2 and q.episode == 3 and q.quality == 2160


def test_saver_and_hevc_flags(app):
    with app.app_context():
        q = search_query({"tmdb_id": 438631, "quality": "saver", "hevc": True})
        plain = search_query({"tmdb_id": 438631, "quality": "720", "hevc": True})
    assert q.saver and q.hevc and q.quality is None
    assert not plain.saver and not plain.hevc and plain.quality == 720


def test_namesakes_are_flagged_for_year_matching(app, svc):
    svc.tmdb.namesake = True
    with app.app_context():
        assert search_query({"tmdb_id": 438631}).ambiguous


def test_torrents_route_needs_a_query(client):
    response = client.post("/api/torrents", json={})
    assert response.status_code == 400
    payload = response.get_json()
    assert payload["success"] is False and payload["error"]


def test_torrents_route_passes_the_query_on(client, svc):
    seen = []

    def search(query):
        seen.append(query)
        return {"results": [{"title": "x"}]}

    svc.torrents.search = search
    response = client.post("/api/torrents", json={"tmdb_id": 438631})
    payload = response.get_json()
    assert response.status_code == 200 and payload["success"]
    assert payload["results"] == [{"title": "x"}]
    assert seen[0].imdb_id == "tt1160419" and not seen[0].free_text


# -- /play ------------------------------------------------------------------------------------


def test_play_waits_for_an_empty_result_then_streams(client, svc, monkeypatch):
    slept = []
    monkeypatch.setattr(time, "sleep", slept.append)
    srv = FakeTorrsrv([TorrentFile(0, "readme.txt", 10)], [MAIN, MINI])
    svc.torrserver = srv
    response = client.post("/api/play", json={"magnet": HASH, "title": "Dune"})
    payload = response.get_json()
    assert response.status_code == 200 and payload["success"]
    assert payload["hash"] == HASH
    assert payload["file"]["name"] == MAIN.name  # the largest video wins
    assert [f["index"] for f in payload["files"]] == [
        2,
        1,
    ]  # natural sort: 720p before 1080p
    assert slept == [2]  # one retry after the metadata arrived late
    assert payload["magnet"].startswith(f"magnet:?xt=urn:btih:{HASH}")


def test_play_returns_a_retry_token_without_seeds(client, svc):
    svc.torrserver = FakeTorrsrv([])
    response = client.post("/api/play", json={"magnet": HASH})
    payload = response.get_json()
    assert response.status_code == 504
    assert payload["retry"] is True and payload["hash"] == HASH


def test_play_gives_up_after_three_retries(client, svc, monkeypatch):
    slept = []
    monkeypatch.setattr(time, "sleep", slept.append)
    svc.torrserver = FakeTorrsrv([TorrentFile(0, "readme.txt", 10)])
    response = client.post("/api/play", json={"magnet": HASH})
    payload = response.get_json()
    assert response.status_code == 422 and payload["success"] is False
    assert payload["error"] and slept == [2, 2, 2]


def test_play_selects_the_requested_episode(client, svc):
    e01 = TorrentFile(1, "Show.S01E01.720p.mkv", 1_000_000_000)
    e02 = TorrentFile(2, "Show.S01E02.720p.mkv", 900_000_000)
    svc.torrserver = FakeTorrsrv([e01, e02])
    response = client.post("/api/play", json={"magnet": HASH, "episode": 2})
    assert response.get_json()["file"]["name"].startswith("Show.S01E02")


def test_play_honors_an_explicit_file_index(client, svc):
    svc.torrserver = FakeTorrsrv([MAIN, MINI])
    response = client.post("/api/play", json={"magnet": HASH, "file_index": 2})
    payload = response.get_json()
    assert payload["file"]["index"] == 2  # not the largest file


def test_play_rejects_a_bad_magnet(client, svc):
    svc.torrserver = FakeTorrsrv([MAIN])
    response = client.post("/api/play", json={"magnet": "not-a-magnet"})
    payload = response.get_json()
    assert response.status_code == 400 and payload["success"] is False


def test_play_appends_extra_trackers_encoded(client, svc, monkeypatch):
    monkeypatch.setattr(
        svc.torrents.sktorrent,
        "extra_trackers",
        lambda h: ["http://tracker.example:2710/announce", "udp://peer.example"],
    )
    svc.torrserver = FakeTorrsrv([MAIN])
    response = client.post("/api/play", json={"magnet": HASH})
    magnet = response.get_json()["magnet"]
    expected = (
        "&tr=http%3A%2F%2Ftracker.example%3A2710%2Fannounce&tr=udp%3A%2F%2Fpeer.example"
    )
    assert magnet.endswith(expected)


def test_play_stream_url_follows_the_configured_public_url(client, svc, monkeypatch):
    svc.torrserver = FakeTorrsrv([MAIN])
    response = client.post("/api/play", json={"magnet": HASH})
    assert response.get_json()["stream_url"].startswith("http://localhost:8090/stream/")
    monkeypatch.setattr(config, "TORRSERVER_PUBLIC_URL", "http://ts.lan:8090")
    response = client.post("/api/play", json={"magnet": HASH})
    assert response.get_json()["stream_url"].startswith("http://ts.lan:8090/stream/")


def test_preload_adds_and_warms_the_next_episode(client, svc):
    srv = FakeTorrsrv([TorrentFile(5, "Show.S01E03.720p.mkv", 800_000_000)])
    svc.torrserver = srv
    response = client.post("/api/preload", json={"magnet": HASH})
    payload = response.get_json()
    assert payload["success"] is True and payload["hash"] == HASH
    for _ in range(100):
        if srv.preloaded:
            break
        time.sleep(0.02)
    assert srv.preloaded == [5]


# -- probe / keyframe / transcode --------------------------------------------------------------


def test_probe_reports_no_transcoder_when_ffmpeg_is_missing(client, svc):
    svc.torrserver = FakeTorrsrv([MAIN])
    svc.transcoder = FakeTranscoder(ok=False)
    response = client.get(f"/api/probe/{HASH}/1")
    payload = response.get_json()
    assert payload == {"success": True, "available": False}


def test_probe_returns_the_container_and_codecs(client, svc):
    svc.torrserver = FakeTorrsrv([MAIN])
    svc.transcoder = FakeTranscoder()
    payload = client.get(f"/api/probe/{HASH}/1").get_json()
    assert payload["available"] and payload["probed"]
    assert payload["duration"] == 100.0 and payload["container"] == "matroska"
    assert payload["video_codec"] == "hevc" and payload["fps"] == 24.0
    assert payload["audio_ok"] is False


def test_probe_survives_a_failed_ffprobe(client, svc):
    svc.torrserver = FakeTorrsrv([MAIN])
    tc = FakeTranscoder()
    tc.fail_probe = True
    svc.transcoder = tc
    payload = client.get(f"/api/probe/{HASH}/1").get_json()
    assert payload["available"] and payload["probed"] is False


def test_keyframe_falls_back_to_the_requested_position(client, svc):
    svc.torrserver = FakeTorrsrv([MAIN])
    tc = FakeTranscoder()
    tc.fail_keyframe = True
    svc.transcoder = tc
    payload = client.get(f"/api/keyframe/{HASH}/1?t=3.5").get_json()
    assert payload["start"] == 3.5
    assert client.get(f"/api/keyframe/{HASH}/1?t=-5").get_json()["start"] == 0.0


def test_transcode_streams_fragmented_mp4(client, svc):
    svc.torrserver = FakeTorrsrv([MAIN])
    svc.transcoder = FakeTranscoder()
    response = client.get(f"/api/transcode/{HASH}/1.mp4?start=10&copy=1")
    assert response.status_code == 200
    assert response.headers["Content-Type"].startswith("video/mp4")
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Accel-Buffering"] == "no"
    assert response.get_data() == b"fmp4data"


def test_transcode_reports_busy_slots(client, svc):
    class Busy(FakeTranscoder):
        def stream(
            self, url, start, track, copy_audio=False, video_codec=None, viewer=""
        ):
            raise TranscoderBusy("every slot is busy")

    svc.torrserver = FakeTorrsrv([MAIN])
    svc.transcoder = Busy()
    response = client.get(f"/api/transcode/{HASH}/1.mp4")
    payload = response.get_json()
    assert response.status_code == 503
    assert payload["success"] is False and payload["error"] == "every slot is busy"


# -- torrent stats / stop ------------------------------------------------------------------------


def test_torrent_stats_reads_the_status(client, svc):
    srv = FakeTorrsrv([MAIN])
    srv.status = {
        "connected_seeders": 12,
        "active_peers": 3,
        "download_speed": 1048576.7,
    }
    svc.torrserver = srv
    payload = client.get(f"/api/torrent-stats/{HASH}").get_json()
    assert payload["seeders"] == 12 and payload["peers"] == 3
    assert payload["download_speed"] == 1048576  # truncated to whole bytes


def test_torrent_stats_defaults_and_bad_hashes(client, svc):
    svc.torrserver = FakeTorrsrv([MAIN])
    payload = client.get(f"/api/torrent-stats/{HASH}").get_json()
    assert payload["seeders"] == 0 and payload["peers"] == 0
    assert payload["download_speed"] == 0
    assert client.get("/api/torrent-stats/deadbeef").status_code == 404


def test_torrent_stop_drops_or_maps_an_offline_error(client, svc):
    srv = FakeTorrsrv([MAIN])
    svc.torrserver = srv
    assert client.post(f"/api/torrent-stop/{HASH}").get_json()["success"] is True
    assert srv.dropped == [HASH]
    srv.fail_drop = True
    response = client.post(f"/api/torrent-stop/{HASH}")
    payload = response.get_json()
    assert response.status_code == 502 and payload["success"] is False
    assert client.post("/api/torrent-stop/deadbeef").status_code == 404

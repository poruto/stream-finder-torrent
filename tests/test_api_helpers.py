"""JSON API helpers: value coercion, id lists, TorrServer errors and file lookups."""

import json
from types import SimpleNamespace

import pytest
from flask import Flask
from werkzeug.exceptions import HTTPException

from streamfinder import i18n
from streamfinder.api_helpers import (
    HASH_RE,
    as_float,
    as_int,
    id_list,
    json_body,
    parse_media_type,
    torrent_file,
    torrserver_error,
)
from streamfinder.torrserver import TorrentFile, TorrServerError

EN = i18n.STRINGS["en"]
HASH = "08ada5a7a6183aae1e09d831df6748d566095a10"


@pytest.mark.parametrize(
    "value, expected",
    [
        ("12", 12),
        (12, 12),
        (" 7 ", 7),
        (3.9, 3),
        (None, None),
        ("", None),
        ("abc", None),
    ],
)
def test_as_int(value, expected):
    assert as_int(value) == expected


@pytest.mark.parametrize(
    "value, expected",
    [
        (None, 0.0),
        ("", 0.0),
        ("1.5", 1.5),
        (2, 2.0),
        ("-0.5", -0.5),
        ("abc", 0.0),
        ([], 0.0),
    ],
)
def test_as_float(value, expected):
    assert as_float(value) == expected


@pytest.mark.parametrize(
    "value, expected",
    [
        ("movie", "movie"),
        ("tv", "tv"),
        (None, "movie"),
        ("series", "movie"),
        ("TV", "movie"),
    ],
)
def test_parse_media_type_is_strict(value, expected):
    assert parse_media_type(value) == expected


def test_id_list_parses_and_caps():
    app = Flask(__name__)
    with app.test_request_context("/?ids=1,,two,3&other=9"):
        assert id_list("ids") == [1, 3]
        assert id_list("missing") == []
        assert id_list("ids", limit=1) == [1]
        many = ",".join(str(i) for i in range(45))
        with app.test_request_context(f"/?ids={many}"):
            assert id_list("ids") == list(range(40))


def test_json_body_returns_objects_and_rejects_the_rest():
    app = Flask(__name__)
    with app.test_request_context("/", json={"a": 1}):
        assert json_body() == {"a": 1}
    with app.test_request_context("/", json=["list"]):
        with pytest.raises(HTTPException) as exc:
            json_body()
        assert exc.value.response.status_code == 400
        assert json.loads(exc.value.response.data)["success"] is False
    with app.test_request_context("/"), pytest.raises(HTTPException):
        json_body()


@pytest.mark.parametrize("code", ["offline", "timeout", "error", "no_video"])
def test_torrserver_errors_map_to_translations(code):
    app = Flask(__name__)
    with app.test_request_context("/"):
        response, status = torrserver_error(TorrServerError("boom", code))
    assert status == 502
    payload = response.get_json()
    assert payload["success"] is False
    assert payload["error"] == EN[f"ts_{code}"]


def test_unknown_torrserver_codes_fall_back_to_the_key():
    app = Flask(__name__)
    with app.test_request_context("/"):
        response, _ = torrserver_error(TorrServerError("boom", "weird"))
    assert response.get_json()["error"] == "ts_weird"


class StubTS:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error

    def file(self, info_hash, index, wait=0):
        if self.error:
            raise self.error
        return self.result


def test_torrent_file_variants():
    app = Flask(__name__)
    movie = TorrentFile(3, "Movie.2021.1080p.mkv", 2_000_000_000)
    srt = TorrentFile(4, "Movie.2021.cs.srt", 50_000)
    with app.test_request_context("/"):
        app.extensions["streamfinder"] = SimpleNamespace(torrserver=StubTS(movie))
        assert torrent_file(HASH.lower(), 3).index == 3
        app.extensions["streamfinder"] = SimpleNamespace(torrserver=StubTS(None))
        with pytest.raises(HTTPException) as missing:
            torrent_file(HASH, 3)
        assert missing.value.code == 404  # unknown index
        app.extensions["streamfinder"] = SimpleNamespace(torrserver=StubTS(srt))
        with pytest.raises(HTTPException) as subs:
            torrent_file(HASH, 4)
        assert subs.value.code == 404  # subtitles are not playable
        app.extensions["streamfinder"] = SimpleNamespace(
            torrserver=StubTS(error=TorrServerError("offline", "offline"))
        )
        with pytest.raises(HTTPException) as down:
            torrent_file(HASH, 3)
        assert down.value.code == 502
        app.extensions["streamfinder"] = SimpleNamespace(torrserver=StubTS(movie))
        with pytest.raises(HTTPException) as bad:
            torrent_file("08ADA5A7A6183AAE1E09D831DF6748D566095A10", 3)
        assert bad.value.code == 404  # only lowercase hex passes the hash check


def test_hash_re_only_matches_lowercase_hex():
    assert HASH_RE.fullmatch("08ada5a7a6183aae1e09d831df6748d566095a10")
    assert HASH_RE.fullmatch("08ADA5A7A6183AAE1E09D831DF6748D566095A10") is None
    assert (
        HASH_RE.fullmatch("08ada5a7a6183aae1e09d831df6748d566095a1") is None
    )  # 39 chars

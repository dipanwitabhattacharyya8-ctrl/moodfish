"""The E1 download script: its list and its downloader, against a local server (no internet)."""

from __future__ import annotations

import hashlib
import http.server
import io
import re
import sys
import threading
import zipfile

import pytest

from conftest import REPO

sys.path.insert(0, str(REPO / "tools"))
import fetch_downloads as fd  # noqa: E402

DATA = bytes(range(256)) * 4000            # about 1 MB
SHA = hashlib.sha256(DATA).hexdigest()


class Server(http.server.BaseHTTPRequestHandler):
    files: dict = {}
    drop_once: set = set()
    requests: list = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        Server.requests.append((self.path, self.headers.get("Range")))
        if self.path == "/page":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<html>quota exceeded</html>")
            return
        body = self.files.get(self.path)
        if body is None:
            self.send_error(404)
            return
        start = 0
        wanted = re.match(r"bytes=(\d+)-", self.headers.get("Range") or "")
        if wanted:
            start = int(wanted.group(1))
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(body) - start))
        self.end_headers()
        if self.path in self.drop_once:             # the connection dies half way, once
            self.drop_once.discard(self.path)
            self.wfile.write(body[start:start + (len(body) - start) // 2])
            self.close_connection = True
            return
        self.wfile.write(body[start:])


@pytest.fixture
def server():
    zipped = io.BytesIO()
    with zipfile.ZipFile(zipped, "w") as z:
        z.writestr("a.pgn", "1. e4 e5 *")
    Server.files = {"/data.bin": DATA, "/good.zip": zipped.getvalue(), "/bad.zip": b"not a zip at all"}
    Server.drop_once, Server.requests = set(), []
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def item(server, path="/data.bin", **kw):
    return fd.Item("test", "sub/" + path.strip("/"), server + path, **kw)


def test_download_verify_and_skip(server, tmp_path):
    f = fd.Fetcher(tmp_path, wait=0)
    it = item(server, size=len(DATA), sha256=SHA)
    assert f.fetch(it) == "downloaded" and (tmp_path / it.path).read_bytes() == DATA
    assert f.fetch(it) == "already" and len(Server.requests) == 1
    (tmp_path / it.path).write_bytes(b"damaged")
    assert f.fetch(it) == "downloaded" and (tmp_path / it.path).read_bytes() == DATA


def test_resume_a_partial_file(server, tmp_path):
    it = item(server, size=len(DATA), sha256=SHA)
    part = tmp_path / (it.path + ".part")
    part.parent.mkdir(parents=True)
    part.write_bytes(DATA[:300_000])
    f = fd.Fetcher(tmp_path, wait=0)
    assert f.fetch(it) == "downloaded"
    assert Server.requests == [("/data.bin", "bytes=300000-")] and f.received == len(DATA) - 300_000
    assert not part.exists()


@pytest.mark.parametrize("size", [len(DATA), None])
def test_a_dropped_connection_resumes(server, tmp_path, size):
    Server.drop_once.add("/data.bin")
    it = item(server, size=size, sha256=SHA if size else None)
    assert fd.Fetcher(tmp_path, wait=0).fetch(it) == "downloaded"
    assert (tmp_path / it.path).read_bytes() == DATA      # not silently truncated, even with no known size
    assert len(Server.requests) == 2 and Server.requests[1][1] is not None


@pytest.mark.parametrize("path, kw, message", [
    ("/data.bin", {"sha256": "0" * 64}, "checksum"),
    ("/data.bin", {"size": 5}, "size"),
    ("/bad.zip", {"check": "zip"}, "zip"),
    ("/page", {}, "web page"),
    ("/missing", {}, "404"),
])
def test_wrong_files_are_never_kept(server, tmp_path, path, kw, message):
    it = item(server, path, **kw)
    with pytest.raises(RuntimeError, match=message):
        fd.Fetcher(tmp_path, attempts=2, wait=0).fetch(it)
    assert not (tmp_path / it.path).exists()


def test_good_zip_is_accepted(server, tmp_path):
    assert fd.Fetcher(tmp_path, wait=0).fetch(item(server, "/good.zip", check="zip")) == "downloaded"


def test_zstd_headers():
    assert fd.is_zstd(b"\x28\xb5\x2f\xfd")
    assert fd.is_zstd(b"\x50\x2a\x4d\x18")        # what Lichess's files start with
    assert not fd.is_zstd(b"<htm") and not fd.is_zstd(b"")


def test_lichess_list_uses_only_expected_names():
    pages = {
        "list.txt": "https://database.lichess.org/broadcast/lichess_db_broadcast_2026-01.pgn.zst\n"
                    "https://evil.example/x.exe\n../../lichess_db_broadcast_2026-02.pgn.zst\n",
        "sha256sums.txt": "a" * 64 + "  lichess_db_broadcast_2026-01.pgn.zst\nnonsense line\n",
    }
    items = fd.lichess_items(lambda url: pages[url.rsplit("/", 1)[1]])
    assert [i.url for i in items] == [fd.LICHESS + f"lichess_db_broadcast_2026-0{m}.pgn.zst" for m in (1, 2)]
    assert items[0].sha256 == "a" * 64 and items[1].sha256 is None
    assert all(".." not in i.path for i in items)
    with pytest.raises(RuntimeError):
        fd.lichess_items(lambda url: "")


def test_twic_stops_at_the_first_unpublished_issue():
    items = fd.twic_items(lambda url: any(str(n) in url for n in (1670, 1671, 1673)))
    assert [i.path for i in items] == ["data/twic/twic1670g.zip", "data/twic/twic1671g.zip"]


def test_pinned_list_is_sane():
    items = fd.static_items()
    assert len({i.path.lower() for i in items}) == len(items)
    assert all(i.url.startswith("https://") and ".." not in i.path for i in items)
    assert all(re.fullmatch(r"[0-9a-f]{64}", i.sha256) for i in items if i.sha256)
    assert all(i.sha256 and i.size for i in items if i.group in ("wheels", "maia2") or i.path.endswith(".pt"))
    names = [i.path for i in items]
    for needed in ("py313/torch-2.15.0+cpu-cp313", "py312/torch-2.8.0+cpu-cp312", "py312/maia2-0.11.0", "py313/chess-1.11.2",
                   "maia3-5m.pt", "maia3-23m.pt", "rapid_model.pt", "players_list_xml.zip", "Philidor.zip"):
        assert any(needed in n for n in names), needed


def test_written_list_matches_the_script():
    written = (REPO / "tools" / "DOWNLOADS.md").read_text(encoding="utf-8")
    assert written == fd.render_markdown()
    assert "**Total:" in written and "YOU click it" in written


def test_destination_inside_the_repository_is_refused(capsys):
    with pytest.raises(SystemExit):
        fd.main(["--dest", str(REPO / "data" / "downloads")])
    assert "outside the repository" in capsys.readouterr().err
    assert not (REPO / "data" / "downloads").exists()


def test_lumbra_file_is_recognised(tmp_path, monkeypatch):
    monkeypatch.setattr(fd, "LUMBRA_MIN_BYTES", 10)
    folder = tmp_path / "data" / "lumbra"
    folder.mkdir(parents=True)
    assert fd.lumbra_file(tmp_path) is None
    (folder / "page.7z").write_bytes(b"<html>" + b"x" * 50)
    assert fd.lumbra_file(tmp_path) is None
    (folder / "OTB.7z").write_bytes(b"7z\xbc\xaf\x27\x1c" + b"x" * 50)
    assert fd.lumbra_file(tmp_path).name == "OTB.7z"

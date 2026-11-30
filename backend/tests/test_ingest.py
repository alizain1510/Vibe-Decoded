"""Zip extraction safety and GitHub URL handling. No network access."""

import io
import stat
import zipfile

import pytest

from app.ingest import IngestError, Limits, download_github_zip, extract_zip, parse_github_url

LIMITS = Limits(max_upload_bytes=5 * 1024 * 1024, max_files=150, max_file_bytes=512 * 1024)


def make_zip(entries: dict[str, bytes], symlinks: dict[str, str] | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
        for name, target in (symlinks or {}).items():
            info = zipfile.ZipInfo(name)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, target)
    return buf.getvalue()


def test_keeps_python_files_and_strips_single_top_folder(tmp_path):
    data = make_zip({
        "repo-main/app.py": b"print(1)\n",
        "repo-main/pkg/util.py": b"x = 1\n",
        "repo-main/README.md": b"# readme\n",
        "repo-main/venv/lib/site.py": b"y = 2\n",
        "repo-main/.git/hooks/h.py": b"z = 3\n",
        "repo-main/env2/pyvenv.cfg": b"home=/x\n",
        "repo-main/env2/lib/x.py": b"w = 4\n",
    })
    files = extract_zip(data, tmp_path, LIMITS)
    assert files == ["app.py", "pkg/util.py"]
    assert (tmp_path / "app.py").read_bytes() == b"print(1)\n"
    assert not (tmp_path / "README.md").exists()


def test_bytes_are_written_unmodified(tmp_path):
    raw = b"\xef\xbb\xbfdef f():\r\n    return 1\r\n"
    extract_zip(make_zip({"a.py": raw}), tmp_path, LIMITS)
    assert (tmp_path / "a.py").read_bytes() == raw


@pytest.mark.parametrize("evil", ["../evil.py", "a/../../evil.py", "/etc/evil.py", "..\\evil.py", "C:/evil.py"])
def test_zip_slip_is_rejected(tmp_path, evil):
    dest = tmp_path / "dest"
    dest.mkdir()
    data = make_zip({"ok.py": b"x = 1\n", evil: b"bad = 1\n"})
    with pytest.raises(IngestError) as exc:
        extract_zip(data, dest, LIMITS)
    assert exc.value.status == 400
    assert not (tmp_path / "evil.py").exists()
    assert list(dest.iterdir()) == []  # nothing is written when the archive is rejected


def test_symlinks_are_skipped(tmp_path):
    data = make_zip({"a.py": b"x = 1\n"}, symlinks={"link.py": "/etc/passwd"})
    assert extract_zip(data, tmp_path, LIMITS) == ["a.py"]
    assert not (tmp_path / "link.py").exists()


def test_upload_size_cap(tmp_path):
    with pytest.raises(IngestError) as exc:
        extract_zip(b"x" * (LIMITS.max_upload_bytes + 1), tmp_path, LIMITS)
    assert exc.value.status == 413 and "5 MB" in exc.value.message


def test_file_count_cap(tmp_path):
    data = make_zip({f"m{i}.py": b"x = 1\n" for i in range(151)})
    with pytest.raises(IngestError) as exc:
        extract_zip(data, tmp_path, LIMITS)
    assert exc.value.status == 413 and "151 Python files" in exc.value.message


def test_per_file_size_cap(tmp_path):
    data = make_zip({"big.py": b"#" * (LIMITS.max_file_bytes + 1)})
    with pytest.raises(IngestError) as exc:
        extract_zip(data, tmp_path, LIMITS)
    assert exc.value.status == 413 and "big.py" in exc.value.message


def test_non_project_content_is_rejected(tmp_path):
    with pytest.raises(IngestError) as exc:
        extract_zip(make_zip({"photo.jpg": b"\xff\xd8", "notes.txt": b"hi"}), tmp_path, LIMITS)
    assert "No Python files" in exc.value.message


def test_not_a_zip(tmp_path):
    with pytest.raises(IngestError) as exc:
        extract_zip(b"this is not a zip", tmp_path, LIMITS)
    assert "not a valid zip" in exc.value.message


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://github.com/psf/requests", ("psf", "requests", None)),
        ("https://github.com/psf/requests/", ("psf", "requests", None)),
        ("https://github.com/psf/requests.git", ("psf", "requests", None)),
        ("https://github.com/psf/requests/tree/main", ("psf", "requests", "main")),
    ],
)
def test_parse_github_url(url, expected):
    assert parse_github_url(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/psf/requests",
        "https://github.com.evil.com/psf/requests",
        "https://evil.com/github.com/psf/requests",
        "https://github.com/psf",
        "https://github.com/psf/requests/tree/../../x",
        "file:///etc/passwd",
    ],
)
def test_rejects_non_github_urls(url):
    with pytest.raises(IngestError):
        parse_github_url(url)


def test_download_uses_https_archive_and_caps_size():
    seen = []

    def fake_fetch(url, max_bytes):
        seen.append((url, max_bytes))
        return make_zip({"r-main/a.py": b"x = 1\n"})

    name, data = download_github_zip("https://github.com/psf/requests", LIMITS, fetch=fake_fetch)
    assert name == "requests" and data.startswith(b"PK")
    assert seen == [("https://github.com/psf/requests/archive/HEAD.zip", LIMITS.max_upload_bytes)]

    with pytest.raises(IngestError) as exc:
        download_github_zip("https://github.com/a/b", LIMITS, fetch=lambda u, m: b"x" * (m + 1))
    assert exc.value.status == 413


def test_redirects_leaving_github_are_refused():
    import urllib.request

    from app.ingest import _GitHubOnlyRedirects

    handler = _GitHubOnlyRedirects()
    req = urllib.request.Request("https://github.com/a/b/archive/HEAD.zip")
    with pytest.raises(IngestError):
        handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example/x.zip")
    ok = handler.redirect_request(req, None, 302, "Found", {}, "https://codeload.github.com/a/b/zip/HEAD")
    assert ok.full_url == "https://codeload.github.com/a/b/zip/HEAD"

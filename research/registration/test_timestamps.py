"""Time stamps, against a throwaway authority made by openssl: no network."""

from __future__ import annotations

import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import timestamps as ts  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("openssl") is None, reason="needs openssl")

CONFIG = """
[req]
distinguished_name = name
[name]
[root]
basicConstraints = critical, CA:TRUE
[signer]
extendedKeyUsage = critical, timeStamping
[tsa]
default_tsa = here
[here]
serial = {folder}/serial
crypto_device = builtin
signer_digest = sha256
default_policy = 1.2.3.4
digests = sha256
accuracy = secs:1
"""


@pytest.fixture(scope="module")
def authority(tmp_path_factory) -> Path:
    """A root and a signer allowed to stamp."""
    folder = tmp_path_factory.mktemp("authority")
    (folder / "ca.cnf").write_text(CONFIG.format(folder=folder.as_posix()), encoding="utf-8")
    (folder / "serial").write_text("01\n", encoding="utf-8")

    def run(*args: str) -> None:
        subprocess.run(["openssl", *args], cwd=folder, check=True, capture_output=True)
    run("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", "root.key", "-out", "root.pem", "-days", "2",
        "-subj", "//CN=root" if sys.platform == "win32" else "/CN=root", "-config", "ca.cnf", "-extensions", "root")
    run("req", "-newkey", "rsa:2048", "-nodes", "-keyout", "tsa.key", "-out", "tsa.csr",
        "-subj", "//CN=tsa" if sys.platform == "win32" else "/CN=tsa", "-config", "ca.cnf")
    run("x509", "-req", "-in", "tsa.csr", "-CA", "root.pem", "-CAkey", "root.key", "-CAcreateserial", "-days", "2",
        "-extfile", "ca.cnf", "-extensions", "signer", "-out", "tsa.pem")
    return folder


@pytest.fixture
def send(authority, monkeypatch):
    monkeypatch.setattr(ts.certifi, "where", lambda: str(authority / "root.pem"))

    def reply(_url: str, query: bytes) -> bytes:
        (authority / "q.tsq").write_bytes(query)
        subprocess.run(["openssl", "ts", "-reply", "-config", "ca.cnf", "-section", "here", "-queryfile", "q.tsq",
                        "-signer", "tsa.pem", "-inkey", "tsa.key", "-out", "r.tsr"], cwd=authority, check=True,
                       capture_output=True)
        return (authority / "r.tsr").read_bytes()
    return reply


@pytest.fixture
def protocol(tmp_path) -> Path:
    path = tmp_path / "PROTOCOL_X.md"
    path.write_bytes(b"# what will be tested\n")
    return path


def test_both_stamps_hold_and_t0_is_the_later_time(protocol, tmp_path, send):
    times = ts.stamp(protocol, tmp_path / "stamps", send)
    assert set(times) == set(ts.AUTHORITIES) and times == ts.verify(protocol, tmp_path / "stamps")
    assert all(abs(datetime.now(timezone.utc) - t) < timedelta(minutes=5) for t in times.values())
    early, late = datetime(2026, 12, 26, 19, 0, 1, tzinfo=timezone.utc), datetime(2026, 12, 26, 19, 0, 9,
                                                                               tzinfo=timezone.utc)
    assert ts.t0({"a": late, "b": early}) == "2026-12-26T19:00:09Z"


def test_a_changed_file_or_a_missing_stamp_is_refused(protocol, tmp_path, send):
    ts.stamp(protocol, tmp_path / "stamps", send)
    protocol.write_bytes(b"# something else\n")
    with pytest.raises(ts.BadStamp):
        ts.verify(protocol, tmp_path / "stamps")
    with pytest.raises(ts.BadStamp, match="no PROTOCOL_X.md.digicert.tsr"):
        ts.verify(protocol, tmp_path / "elsewhere")


def test_a_file_is_stamped_once_and_only_with_unix_line_ends(protocol, tmp_path, send):
    ts.stamp(protocol, tmp_path / "stamps", send)
    with pytest.raises(ts.BadStamp, match="stamped before"):
        ts.stamp(protocol, tmp_path / "stamps", send)
    protocol.write_bytes(b"# what will be tested\r\n")
    with pytest.raises(ts.BadStamp, match="line ends"):
        ts.stamp(protocol, tmp_path / "other", send)

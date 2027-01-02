"""The deposit must carry what its own description promises.

Three bundles were built before anyone checked: 2026-08-30 had no live
evidence, 2026-08-31 had no records or pre-registrations, and the rebuilt
2026-08-31 still lacked RESULTS.md (the headline record, missed by a
RESULTS_* glob), seven more gated records, and five evidence trees including
the ones behind RESULTS_TRACE_LIVE.md and RESULTS_MULTINODE.md. Each was the
same defect: a hand-kept list beside another hand-kept list. These tests hold
the bundler to the gate and to the analysis scripts, which are the only two
places that know what a record is and what it reads.

Run: python -m pytest eval/tests/test_archive_zenodo.py -q
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

EVAL_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = EVAL_DIR.parent

spec = importlib.util.spec_from_file_location(
    "archive_zenodo", EVAL_DIR / "scripts" / "archive_zenodo.py")
az = importlib.util.module_from_spec(spec)
spec.loader.exec_module(az)


def _resolved() -> set[str]:
    """Archive names the bundler would write, computed the way main() does."""
    eval_files, missing = az.collect(az.EVAL_DIR, az.INCLUDE + az.evidence_dirs())
    eval_files = [p for p in eval_files if not az.is_not_evidence(p)]
    records = [f"research/analysis/{n}" for n in az.gated_records()
               if (REPO_DIR / "research" / "analysis" / n).exists()]
    repo_files, repo_missing = az.collect(az.REPO_DIR, az.REPO_INCLUDE + records)
    # The raw DuckDBs are gitignored and Zenodo-archived, so on a clean clone
    # (CI) that glob is legitimately empty and the bundler would refuse to
    # build -- correct for the bundler, since a deposit without them is not
    # the deposit. These tests check what git carries; that one absence is
    # tolerated and nothing else is.
    tolerated = {"results/*.duckdb"}
    assert set(missing) <= tolerated and not repo_missing, (missing, repo_missing)
    names = {str(p.relative_to(EVAL_DIR)).replace("\\", "/") for p in eval_files}
    names |= {str(p.relative_to(REPO_DIR)).replace("\\", "/") for p in repo_files}
    return names


def test_every_record_the_gate_names_is_in_the_deposit():
    names = _resolved()
    for record in az.gated_records():
        assert (f"research/analysis/{record}" in names
                or f"results/security/{record}" in names), \
            f"{record} is a gated record and is not in the deposit"


def test_the_headline_record_is_in_the_deposit():
    """The one a RESULTS_* glob cannot see."""
    assert "research/analysis/RESULTS.md" in _resolved()


def test_every_evidence_tree_an_analysis_reads_is_in_the_deposit():
    names = _resolved()
    token = re.compile(r"[a-z0-9_]+_evidence[a-z0-9_]*|wp14_attempt[0-9]+")
    sources = list((REPO_DIR / "research" / "analysis").glob("analysis_*.py"))
    sources.append(REPO_DIR / "scripts" / "reproduce.py")
    for src in sources:
        for t in set(token.findall(src.read_text(encoding="utf-8"))):
            tree = EVAL_DIR / "results" / t
            if not tree.is_dir() or any(m in t for m in az.NOT_EVIDENCE):
                continue
            assert any(n.startswith(f"results/{t}/") for n in names), \
                f"{src.name} reads results/{t}/ and the deposit does not carry it"


def test_no_mock_or_probe_artifact_travels_as_evidence():
    for name in _resolved():
        assert not any(m in name for m in az.NOT_EVIDENCE), \
            f"{name} is a mock/probe artifact and must not be in the deposit"


def test_the_bundler_can_fail():
    """A gate that cannot fail is not a gate."""
    fake = Path(EVAL_DIR / "results" / "wave4_jointstress_PROBE_MOCK.duckdb")
    assert az.is_not_evidence(fake)
    assert not az.is_not_evidence(EVAL_DIR / "results" / "raw_sim_v2.duckdb")


@pytest.fixture
def small_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repository of one commit that the builder takes for its own: a table, a binary file, a page; one database
    that git does not hold."""
    repo = tmp_path / "repo"
    (repo / "eval" / "results").mkdir(parents=True)
    (repo / "docs").mkdir()
    (repo / "eval" / "results" / "runs.csv").write_bytes(b"run,J\n1,0.5\n")
    (repo / "eval" / "results" / "plot.png").write_bytes(b"\x89PNG\r\n\x1a\n\0")
    (repo / "docs" / "GUIDE.md").write_bytes(b"# Guide\n")
    git = ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", "-c", "core.autocrlf=false"]
    for command in (["init", "-q"], ["add", "."], ["commit", "-qm", "init"]):
        subprocess.run([*git, *command], cwd=repo, check=True)
    (repo / "eval" / "results" / "runs.duckdb").write_bytes(b"DUCK\r\n")
    for name, value in {"REPO_DIR": repo, "EVAL_DIR": repo / "eval", "INCLUDE": ["results/*"],
                        "REPO_INCLUDE": ["docs/GUIDE.md"], "CREATORS_FILE": repo / "creators.json",
                        "gated_records": list, "evidence_dirs": list}.items():
        monkeypatch.setattr(az, name, value)
    monkeypatch.setattr(sys, "argv", ["archive_zenodo.py", "--out", str(tmp_path / "out")])
    return repo


def test_every_tracked_file_goes_in_with_gits_own_bytes(tmp_path, small_repository):
    """A Windows checkout holds some texts with CRLF where the commit has LF. The record promises a comparison
    byte for byte, and the build of 2026-12-25 carried 138 such files."""
    (small_repository / "eval" / "results" / "runs.csv").write_bytes(b"run,J\r\n1,0.5\r\n")
    az.main()
    bundle, = (tmp_path / "out").glob("*.zip")
    with zipfile.ZipFile(bundle) as z:
        held = {n: z.read(n) for n in z.namelist()}
    manifest = json.loads(held.pop("MANIFEST.sha256.json"))
    assert held == {"results/runs.csv": b"run,J\n1,0.5\n", "results/plot.png": b"\x89PNG\r\n\x1a\n\0",
                    "results/runs.duckdb": b"DUCK\r\n", "docs/GUIDE.md": b"# Guide\n"}
    assert manifest == {n: hashlib.sha256(data).hexdigest() for n, data in held.items()}


def test_a_file_changed_since_the_commit_stops_the_build(tmp_path, small_repository, capsys):
    (small_repository / "docs" / "GUIDE.md").write_bytes(b"# Guide, edited\n")
    with pytest.raises(SystemExit):
        az.main()
    assert "docs/GUIDE.md" in capsys.readouterr().out
    assert not list((tmp_path / "out").glob("*.zip"))


def test_every_pre_registration_is_in_the_deposit():
    names = _resolved()
    preregs = sorted((REPO_DIR / "research" / "analysis").glob("PREREG_*.md"))
    assert len(preregs) >= 45
    for p in preregs:
        assert f"research/analysis/{p.name}" in names, p.name


def test_every_public_draw_is_in_the_deposit():
    """The seeds of a campaign with a draw come from its round: without that file the deposit
    could neither rebuild the record nor show that the demand was not known beforehand."""
    draws = sorted((REPO_DIR / "research" / "analysis").glob("*_DRAW.json"))
    assert [p.name for p in draws] == ["REFUSAL_DRAW.json"]
    assert {f"research/analysis/{p.name}" for p in draws} <= _resolved()


def test_the_description_says_which_campaign_has_no_database():
    """REFUSAL's runner writes one CSV per experiment and no DuckDB file; the page may not promise one."""
    results = EVAL_DIR / "results"
    assert not list(results.glob("*refusal*.duckdb"))
    tables = {f"results/{p.name}" for p in results.glob("metrics_matrix_refusal*.csv.gz")}
    assert len(tables) == 4 and tables <= _resolved()
    description = az.DEPOSIT_METADATA["metadata"]["description"]
    databases, tables_part = description.split("the level-playing-field campaigns)", 1)
    assert "refused request" not in databases
    assert "four CSV files with one row per run" in tables_part


def test_every_commit_map_the_guide_names_is_in_the_deposit():
    """The records cite commits by hash, and the history was rewritten three
    times. docs/COMMIT_MAP.md tells the reader which map resolves which hash;
    the bundle of 2026-11-10 carried the guide and one of its three maps."""
    guide = (REPO_DIR / "docs" / "COMMIT_MAP.md").read_text(encoding="utf-8")
    maps = set(re.findall(r"commit-map[0-9-]*\.txt", guide))
    assert len(maps) >= 3, maps
    names = _resolved()
    for name in sorted(maps):
        assert f"docs/{name}" in names, f"COMMIT_MAP.md sends the reader to {name}"


def test_the_deposit_says_when_github_received_each_protocol():
    """The page, its table and the saved log: whoever has only the deposit can check the order of text and run."""
    files, missing = az.collect(az.REPO_DIR, az.REPO_INCLUDE)
    names = {p.name for p in files}
    assert not missing and {"PUSH_ANCHORS.md", "push-anchors.csv", "push-log-2027-01-02.csv.gz"} <= names
    assert "docs/PUSH_ANCHORS.md (included)" in az.DEPOSIT_METADATA["metadata"]["description"]


def test_every_document_the_description_names_is_in_the_deposit():
    """The deposit's page points to eval/README.md for the database schema; a
    reader who has only the deposit must find it there."""
    description = az.DEPOSIT_METADATA["metadata"]["description"]
    named = set(re.findall(r"[\w/]+/[\w]+\.md", description))
    assert {"docs/REPRODUCE.md", "eval/README.md"} <= named, named
    names = _resolved()
    for name in sorted(named):
        assert name in names, f"the description names {name}"


def test_the_description_survives_the_zenodo_form():
    """Zenodo's editor reads asterisks as markup: version 3's page shows
    "PREREG_.md and RESULTS_.md". The page is also where a reader starts, so it
    gives the repository's address, and it claims only what the gate does."""
    description = az.DEPOSIT_METADATA["metadata"]["description"]
    assert "*" not in description, description
    assert "https://github.com/mohaimin-8/polyforge" in description
    assert "every published record" not in description
    assert "two campaigns" in description, "the two late protocols are part of what the page claims"


def test_creators_come_from_the_tracked_file(tmp_path):
    """deposit.json lives in a gitignored directory and is rewritten on every
    build, so the names must come from somewhere the rebuild after B1 will
    still find them."""
    f = tmp_path / "zenodo_creators.json"
    f.write_text('[{"name": "Doe, Jane", "affiliation": "RUET", '
                 '"orcid": "0000-0002-1825-0097"}]', encoding="utf-8")
    got = az.creators(f)
    assert got == [{"name": "Doe, Jane", "affiliation": "RUET",
                    "orcid": "0000-0002-1825-0097"}]
    meta = az.deposit_metadata(got)["metadata"]
    assert meta["creators"] == got
    assert az.DEPOSIT_METADATA["metadata"]["creators"] is None, "template mutated"


def test_missing_creators_file_yields_the_placeholder(tmp_path):
    assert az.creators(tmp_path / "absent.json") is az.PLACEHOLDER_CREATORS


def test_malformed_creators_refuse_the_build(tmp_path):
    cases = {
        "no comma": '[{"name": "Jane Doe"}]',
        "empty given": '[{"name": "Doe,"}]',
        "not json": '[{"name": "Doe, Jane"',
        "bad orcid": '[{"name": "Doe, Jane", "orcid": "1234"}]',
        "unknown field": '[{"name": "Doe, Jane", "email": "x@y"}]',
        "empty": '[]',
        "not a list": '{"name": "Doe, Jane"}',
        "unknown contributor type": '[{"name": "Doe, Jane"}, {"name": "Roe, Ann", "type": "Boss"}]',
        "only contributors": '[{"name": "Roe, Ann", "type": "Supervisor"}]',
    }
    for label, text in cases.items():
        f = tmp_path / f"{label}.json"
        f.write_text(text, encoding="utf-8")
        with pytest.raises(SystemExit):
            az.creators(f)


def test_a_supervisor_is_a_contributor_not_a_creator(tmp_path):
    """The supervisor is on the record with the Supervisor role and does not
    join the citation; the student stays the sole creator."""
    f = tmp_path / "zenodo_creators.json"
    f.write_text('[{"name": "Doe, Jane", "affiliation": "RUET"}, '
                 '{"name": "Roe, Ann", "affiliation": "RUET", "type": "Supervisor"}]', encoding="utf-8")
    meta = az.deposit_metadata(az.creators(f))["metadata"]
    assert meta["creators"] == [{"name": "Doe, Jane", "affiliation": "RUET"}]
    assert meta["contributors"] == [{"name": "Roe, Ann", "affiliation": "RUET", "type": "Supervisor"}]
    assert "contributors" not in az.deposit_metadata([{"name": "Doe, Jane"}])["metadata"]

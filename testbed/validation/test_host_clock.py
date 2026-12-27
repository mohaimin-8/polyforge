import sys
import time

import pytest

import host_clock as hc

LINE = '"12/27/2026 01:59:40.315","49.606000","8940.836190","341.150000","17.500000","4.000000"'


class FakePowercfg:
    """powercfg with one setting for the mains and one for battery."""

    def __init__(self, stuck: bool = False) -> None:
        self.values, self.calls, self.stuck = {"/setacvalueindex": 0, "/setdcvalueindex": 0}, [], stuck

    def __call__(self, *args: str) -> str:
        self.calls.append(args)
        if args[0] in self.values and not self.stuck:
            self.values = {**self.values, args[0]: int(args[-1])}
        ac, dc = self.values.values()
        return f"    Current AC Power Setting Index: 0x{ac:08x}\n    Current DC Power Setting Index: 0x{dc:08x}\n"


def samples(*clocks: float, user_cores: float = 0.2, host_cores: float = 1.4) -> list[hc.Sample]:
    return [hc.Sample(100.0 + 5 * i, mhz, 8.9, 68.0, host_cores, user_cores) for i, mhz in enumerate(clocks)]


def test_the_limit_holds_inside_the_block_and_is_lifted_after_it():
    fake = FakePowercfg()
    with hc.held(1200, fake):
        assert hc.limits(fake) == (1200, 1200)
    assert hc.limits(fake) == (0, 0)


def test_the_limit_is_lifted_when_the_block_fails():
    fake = FakePowercfg()
    with pytest.raises(ZeroDivisionError), hc.held(1200, fake):
        1 / 0
    assert hc.limits(fake) == (0, 0)


def test_a_limit_that_windows_does_not_take_over_is_an_error():
    with pytest.raises(RuntimeError, match="not taken over"):
        hc.set_limit(1200, FakePowercfg(stuck=True))


def test_a_line_of_typeperf_becomes_clock_watts_degrees_and_busy_threads():
    assert hc.parse(LINE, 2419, 1000.04, threads=8) == hc.Sample(1000.0, 1200, 8.94, 68.0, 1.4, 0.32)


@pytest.mark.parametrize("line", ['"(PDH-CSV 4.0)","a","b","c","d","e"', "", "Exiting, please wait...",
                                  '"t"," ","1","2","3","4"'])
def test_headings_and_messages_are_no_samples(line):
    assert hc.parse(line, 2419, 0.0) is None


def test_the_watch_keeps_its_samples_and_writes_them(tmp_path):
    code = f"import time\nfor _ in range(3): print({LINE!r}, flush=True)\ntime.sleep(60)"
    path, start = tmp_path / "log" / "clock.csv", time.time() - 1
    with hc.Watch(path, [sys.executable, "-c", code], nominal=2419) as watch:
        until = time.time() + 20
        while len(watch.samples) < 3 and time.time() < until:
            time.sleep(0.05)
    assert [s.mhz for s in watch.between(start, time.time() + 1)] == [1200, 1200, 1200]
    assert watch.between(0, start) == []
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "unix,mhz,watt,celsius,host_cores,user_cores" and len(lines) == 4


def test_a_second_watch_appends_without_a_second_heading(tmp_path):
    for _ in range(2):
        with hc.Watch(tmp_path / "clock.csv", [sys.executable, "-c", f"print({LINE!r})"], nominal=2419) as watch:
            watch.process.wait(20)
            watch.thread.join(20)
    assert (tmp_path / "clock.csv").read_text(encoding="utf-8").count("unix") == 1
    assert len((tmp_path / "clock.csv").read_text(encoding="utf-8").splitlines()) == 3


def test_a_steady_clock_is_no_problem():
    record = hc.summary(samples(*[1200] * 19, 900), 1200)
    assert record["steady_share"] == 0.95 and record["min_mhz"] == 900
    assert hc.problem(record) is None


def test_a_clock_that_leaves_the_limit_too_often_is_a_problem():
    assert "90% of the samples" in hc.problem(hc.summary(samples(*[1200] * 9, 1130), 1200))


def test_a_laptop_that_is_used_beside_the_run_is_a_problem():
    few, many = (hc.summary(samples(*[1200] * 20, user_cores=c), 1200) for c in (hc.QUIET_CORES, 0.9))
    assert few["user_cores"] == hc.QUIET_CORES and few["host_cores"] == 1.4 and hc.problem(few) is None
    still, busy = (hc.summary(samples(*[1200] * 20, host_cores=c), 1200) for c in (hc.HOST_CORES, 1.88))
    assert hc.problem(still) is None and "1.88 threads" in hc.problem(busy)
    assert "Windows' programs kept 0.90 threads busy" in hc.problem(many)


def test_no_sample_is_a_problem_and_no_record_is_none():
    assert "not recorded" in hc.problem(hc.summary([], 1200))
    assert hc.problem(None) is None


def test_the_command_line_takes_two_words_only():
    with pytest.raises(SystemExit, match="show"):
        hc.main(["hold"])

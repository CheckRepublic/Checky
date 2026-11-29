"""The tally of the usage log: read in pieces, it must count what a reading of the whole log counts."""

import json

from checky.llm.usage import UsageLog, _cost, _parse_lines, _Tally, now_iso


def write(path, *entries, end="\n"):
    with open(path, "a", encoding="utf-8") as fh:
        fh.write("".join(json.dumps(e) + "\n" for e in entries[:-1]) + json.dumps(entries[-1]) + end)


def test_a_tally_read_in_pieces_counts_what_the_whole_log_counts(tmp_path):
    log = tmp_path / "usage.jsonl"
    day = "2026-11-29T01:00:00Z"
    tally = _Tally()
    write(log, {"provider": "anthropic", "cost_usd": 1.0, "timestamp": day},
          {"provider": "anthropic", "cost_usd": 2.0, "timestamp": day, "reservation": "r1", "status": "abandoned"})
    tally.read(log)
    # the request settles after it was taken for abandoned: its real cost replaces the worst case
    write(log, {"provider": "anthropic", "cost_usd": 0.5, "timestamp": day, "reservation": "r1"},
          {"provider": "typesafe", "cost_usd": 0.25, "timestamp": "2026-11-28T23:00:00Z"})
    tally.read(log)
    # an abandoned line after the settled one counts nothing, and a line without its end waits
    write(log, {"provider": "anthropic", "cost_usd": 9.0, "timestamp": day, "reservation": "r1", "status": "abandoned"},
          {"provider": "anthropic", "cost_usd": 4.0, "timestamp": day}, end="")
    tally.read(log)
    assert tally.total == {"anthropic": 1.5, "typesafe": 0.25}
    with open(log, "a", encoding="utf-8") as fh:
        fh.write("\n")
    tally.read(log)
    entries = _parse_lines(log.read_text(encoding="utf-8"))
    assert tally.total["anthropic"] == _cost(entries, "anthropic") == 5.5
    assert tally.by_day[("2026-11-29", "anthropic")] == 5.5
    assert tally.by_day[("2026-11-28", "typesafe")] == 0.25
    assert set(tally.counted) == {"r1"}


def test_a_log_that_got_shorter_is_read_again(tmp_path):
    log = tmp_path / "usage.jsonl"
    tally = _Tally()
    write(log, {"provider": "anthropic", "cost_usd": 3.0, "timestamp": now_iso()},
          {"provider": "anthropic", "cost_usd": 2.0, "timestamp": now_iso()})
    tally.read(log)
    log.write_text(json.dumps({"provider": "anthropic", "cost_usd": 1.0, "timestamp": now_iso()}) + "\n")
    assert tally.read(log).total == {"anthropic": 1.0}


def test_the_limit_sees_the_lines_of_another_process(tmp_path):
    log = tmp_path / "usage.jsonl"
    usage = UsageLog(log, {"anthropic": 10.0, "typesafe": 10.0}, {"anthropic": 5.0})
    usage.settle(usage.reserve("anthropic", "m", "p", 1.0), {"provider": "anthropic", "cost_usd": 1.0,
                                                               "timestamp": now_iso()})
    # another process writes its line: the next check counts it, for the day and in all
    write(log, {"provider": "anthropic", "cost_usd": 3.5, "timestamp": now_iso()})
    try:
        usage.reserve("anthropic", "m", "p", 1.0)
    except Exception as err:  # 1.0 + 3.5 + 1.0 crosses the 5 USD of the day
        assert "per day" in str(err)
    else:
        raise AssertionError("the limit of the day did not count the line of the other process")

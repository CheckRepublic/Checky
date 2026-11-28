"""detector.duplicates: the planted copy of the example repository, and the search on small inputs."""

from __future__ import annotations

import pytest

from checky.config import load_ranking
from checky.thinkers.detector_duplicates import common_runs, tokenize
from tests.thinkers.stage2_support import (
    INVOICE_REPORT,
    INVOICE_SERVICE,
    ORDER_SERVICE,
    STAGE2,
    STOCK_REPORT,
    clone_with_commit,
    config,
    findings,
    lines_at,
    run_stage2,
)


def source(lines: int, name: str = "value") -> str:
    return "".join(f"int {name}{i} = compute({i}, \"{name}\");\n" for i in range(lines))


def as_file(path: str, text: str, language: str = "java"):
    return (path, None, *tokenize(text, language))


def test_planted_duplicate_with_the_right_lines(shop, shop_board):
    board, runner = shop_board
    head = next(f.commit for f in runner.frames if f.label == "head")
    report = lines_at(shop, head, STOCK_REPORT)
    start = report.index("        if (rows.size() > 0) {") + 1
    end = max(i for i, line in enumerate(report, start=1) if line == "}")
    found = findings(board, runner, "head", "duplicates")
    note = found[f"duplicates:{INVOICE_REPORT}:{start}|{STOCK_REPORT}:{start}"]
    p = note.payload
    assert p["category"] == "change_risk" and p["files"] == [INVOICE_REPORT, STOCK_REPORT]
    assert p["locations"] == [
        {"path": INVOICE_REPORT, "start": start, "end": end, "role": f"same code as StockReport.java, lines {start} to {end}"},
        {"path": STOCK_REPORT, "start": start, "end": end, "role": f"same code as InvoiceReport.java, lines {start} to {end}"}]
    assert p["measures"]["lines"] == p["measures"]["lines_a"] == p["measures"]["lines_b"] == end - start + 1
    assert p["measures"]["tokens"] > 500 and p["measures"]["whole_lines"]
    assert p["measures"]["module_pair"] == ["billing", "inventory"] and p["measures"]["file_pairs_in_module_pair"] == 1
    assert p["title"] == (f"Duplicate code: lines {start} to {end} of InvoiceReport.java and lines {start} to {end} "
                          f"of StockReport.java hold the same {p['measures']['tokens']} tokens")
    assert note.summary == (f"{INVOICE_REPORT} lines {start} to {end} and {STOCK_REPORT} lines {start} to {end} hold "
                            f"the same {p['measures']['tokens']} tokens.")
    # the line before the run differs in both files, and the lines of the run are the same
    other = lines_at(shop, head, INVOICE_REPORT)
    assert report[start - 2] != other[start - 2] and report[start - 1:end] == other[start - 1:end]
    assert not any("Report.java" in key for key in findings(board, runner, "t0", "duplicates"))


def test_one_finding_per_pair_of_files_counts_the_other_runs(shop_board):
    board, runner = shop_board
    found = [n for key, n in findings(board, runner, "head", "duplicates").items()
             if INVOICE_SERVICE in key and ORDER_SERVICE in key]
    assert len(found) == 1 and found[0].payload["measures"]["runs"] > 1
    assert "; the two files share" in found[0].summary
    assert found[0].payload["measures"]["tokens_in_all_runs"] > found[0].payload["measures"]["tokens"]


def test_files_above_the_size_limit_are_skipped(shop, tmp_path):
    cfg = config(shop, ranking={"thresholds": {"duplicate_max_file_bytes": 1000}})
    lines: list[str] = []
    board, runner = run_stage2(cfg, tmp_path / "b.sqlite", only=STAGE2 - {"briefing.persona", "rank.score"},
                               log=lines.append)
    assert not findings(board, runner, "head", "duplicates")
    assert any("detector.duplicates: head:" in line and "skipped for their size" in line for line in lines)
    board.close()


def test_tokens_drop_comments_and_imports_and_keep_line_numbers():
    text = ("package a.b;\n\nimport a.b.C;\n// a comment with \"quotes\"\n/* a block\n   comment */\n"
            "class X {\n    String s = \"// no comment\"; // trailing\n}\n")
    tokens, starts, lines, _ = tokenize(text, "java")
    assert list(lines) == [7, 8, 9] and list(starts) == [0, 3, 8]
    assert len(tokens) == 9  # class X { / String s = "..." ; / }
    again, _, _, _ = tokenize("class X {\nString s = \"// no comment\";\n}\n", "java")
    assert list(again) == list(tokens)
    typescript, _, ts_lines, _ = tokenize("import { A,\n  B } from './a';\nexport * from './b';\nexport const c = 'x';\n",
                                       "typescript")
    assert list(ts_lines) == [4] and len(typescript) == 6


def test_common_run_is_cut_to_whole_lines():
    shared = source(30)
    a = as_file("A.java", "class A {\n" + shared + "}\n")
    b = as_file("B.java", "class B {\nint other = 1;\n" + shared + "void more() {}\n}\n")
    runs = common_runs([a, b], 60)
    assert len(runs) == 1
    file_a, file_b, tokens, start_a, end_a, start_b, end_b, whole = runs[0]
    assert (file_a, file_b, start_a, end_a, start_b, end_b, whole) == (0, 1, 2, 31, 3, 32, True)
    assert tokens == len(tokenize(shared, "java")[0])
    assert common_runs([a, b], tokens + 1) == []  # shorter than the minimum: no finding


def test_a_run_inside_one_long_line_keeps_its_lines():
    shared = " ".join(f"int value{i} = compute({i});" for i in range(40))
    a = as_file("A.java", f"class A {{ void first() {{ {shared} }} }}\n")
    b = as_file("B.java", f"class B {{\n  void second() {{ {shared} }} }}\n")
    (_, _, tokens, start_a, end_a, start_b, end_b, whole), = common_runs([a, b], 60)
    assert (start_a, end_a, start_b, end_b, whole) == (1, 1, 2, 2, False) and tokens >= 40 * 8


def test_a_block_copied_many_times_costs_one_pair_per_file():
    shared = source(30)
    files = [as_file(f"F{i:02}.java", f"class F{i} {{\n{shared}}}\n") for i in range(12)]
    runs = common_runs(files, 60)
    pairs = {run[:2] for run in runs}
    assert len(pairs) == 11 and {b for _a, b in pairs} == set(range(1, 12))  # every file is paired once, not 66 times
    assert common_runs(files, 60) == runs


def test_maximal_operators_distinguish_increment_on_different_operands():
    a = as_file("A.java", "".join(f"v{i} = a++ + b;\n" for i in range(20)))
    b = as_file("B.java", "".join(f"v{i} = a + ++b;\n" for i in range(20)))
    assert common_runs([a, b], 120) == []


def test_java_and_typescript_operators_and_literals_are_single_tokens():
    for language, words in (
        ("java", ['++', '--', '+=', '==', '!=', '<=', '>=', '&&', '||', '->', '::', '>>', '<<', '>>>=', '...',
                  '1.20e-5F', '0x1.fp+2', '0b01_01L', '"// text"', r"'\n'"]),
        ("typescript", ['=>', '===', '!==', '??=', '**=', '?.', '||=', '...', '.25e+2', '0o755n',
                        '0x10n', '1_000n', '"/* text */"', "'x'"]),
    ):
        assert len(tokenize(" ".join(words), language)[0]) == len(words)
    assert len(tokenize("a/**/b", "java")[0]) == 2


def test_multiline_literals_preserve_end_lines_for_a_duplicate_run():
    for language, quote in (("java", '"' * 3), ("typescript", chr(96))):
        literal = f"{quote}\nimport a.b.C;\n// literal content\n{quote}"
        a = as_file("a", f"A = {literal};\n", language)
        b = as_file("b", f"B = {literal};\n", language)
        tokens, _, _, spans = tokenize(literal, language)
        assert len(tokens) == 1 and spans == {0: (1, 4)}
        (_, _, count, a_start, a_end, b_start, b_end, whole), = common_runs([a, b], 3)
        assert (count, a_start, a_end, b_start, b_end, whole) == (3, 1, 4, 1, 4, False)


@pytest.mark.parametrize("after_block", [False, True], ids=["assignment", "after-block"])
def test_typescript_regex_whitespace_does_not_create_a_duplicate(shop, tmp_path, after_block):
    paths = [f"client/app/orders/pattern-{name}.ts" for name in "abc"]
    repo = tmp_path / "repo"
    if after_block:
        text = "".join(f"if (ready) {{ observe(value{i}); }}\n/a  b/.test(value{i});\n" for i in range(13))
    else:
        text = "".join(f"const match{i} = /a  b/.test(value);\n" for i in range(12))

    def change(git):
        for path, contents in zip(paths, [text, text.replace("/a  b/", "/a b/"), text], strict=True):
            (repo / path).write_text(contents)
        git("add", *paths)

    clone_with_commit(shop, repo, change)
    minimum = load_ranking()["thresholds"]["duplicate_min_tokens"]
    cfg = config(shop, path=repo, ranking={"thresholds": {"duplicate_min_tokens": minimum}})
    board, runner = run_stage2(cfg, tmp_path / "b.sqlite", only={"feed.git", "detector.duplicates"})
    found = [n.payload for n in findings(board, runner, "head", "duplicates").values()
             if set(n.payload["files"]).intersection(paths)]
    found_copy, = found
    assert found_copy["files"] == [paths[0], paths[2]]
    assert found_copy["measures"]["tokens"] == (234 if after_block else minimum)
    assert found_copy["measures"]["whole_lines"]
    board.close()


def test_typescript_distinguishes_regex_literals_from_division():
    literal = r"/[a/]\//gi"
    assert len(tokenize(f"return {literal};", "typescript")[0]) == 3
    assert len(tokenize(f"if (ready) {literal}.test(s);", "typescript")[0]) == 11
    assert len(tokenize("ratio = a / b / c;", "typescript")[0]) == 8
    assert len(tokenize("ratio = get() / b / c;", "typescript")[0]) == 10
    assert len(tokenize("ratio = obj.return / b / c;", "typescript")[0]) == 10
    assert len(tokenize("x = /=/; x /= 2;", "typescript")[0]) == 8


def test_a_slash_after_a_closing_brace_divides_unless_the_brace_closed_a_block():
    """docs/adr/0246: "{a:1} / 2 / 3" divides; "if (a) { } /re/.test(x)" starts a regex."""
    def words(text):
        tokens = _typescript_tokens(text)
        return [word for skipped, word in tokens if word]

    from checky.thinkers.detector_duplicates import _typescript_tokens
    for text in ("const r = {a: 1}.a + {b: 2} / 2 / 3;", "x = {a: {b: 1}} / k / 2;", "y = c ? {a: 1} / 2 / 3 : 0;"):
        assert not any(w.startswith("/") and len(w) > 2 for w in words(text)), text
    for text in ("if (a) { run(); } /x y/.test(s);", "function f() { return 1; }\n/x y/.test(s);",
                 "class A { }\n/x y/.test(s);", "try { a(); } finally { b(); }\n/x y/.test(s);"):
        assert "/x y/" in words(text), text

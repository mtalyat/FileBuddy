import os
import sys
import subprocess
import tempfile
from datetime import datetime, timedelta
from dataclasses import dataclass

GREEN = "\033[32m"
RED = "\033[31m"
RESET = "\033[0m"

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
FB_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "fb.py"))


class TestFailure(Exception):
    def __init__(self, expected: str, actual: str):
        super().__init__("Test assertion failed")
        self.expected = expected
        self.actual = actual


def normalize_lines(path: str) -> list[str]:
    with open(path, "r", encoding="utf-8") as f:
        return [line.rstrip("\n") for line in f.readlines()]

def normalize_path(path: str) -> str:
    return path.replace("\\", "/")


def run_fb(args: list[str], cwd: str, env_overrides: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    cmd = [sys.executable, FB_PATH] + args
    env = os.environ.copy()
    if env_overrides:
        env.update(env_overrides)
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env=env)


def expect_equal(actual, expected):
    if actual != expected:
        raise TestFailure(repr(expected), repr(actual))


def expect_true(condition: bool, expected: str, actual: str):
    if not condition:
        raise TestFailure(expected, actual)


def ensure_success(result: subprocess.CompletedProcess):
    if result.returncode != 0:
        expected = "Return code 0"
        actual = (
            f"Return code {result.returncode}\n"
            f"STDOUT:\n{result.stdout}\n"
            f"STDERR:\n{result.stderr}"
        )
        raise TestFailure(expected, actual)


def write_file(path: str, text: str):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def setup_fixture(root: str):
    write_file(os.path.join(root, "test.txt"), "Hello world!\nHello cow!\nBye pig!\n")
    write_file(os.path.join(root, "notes.md"), "Notes line\n")
    write_file(os.path.join(root, "header.h"), "#pragma once\n")
    write_file(os.path.join(root, "folder2", "test"), "test\n")
    write_file(os.path.join(root, "folder2", "folder", "test"), "test\n")


@dataclass
class TestCase:
    test_id: str
    description: str
    func: callable


def test_list_recursive(root: str):
    result = run_fb(["list", "-d", ".", "-r", "-o", "out.txt"], root)
    ensure_success(result)
    actual = set(normalize_lines(os.path.join(root, "out.txt")))
    expected = {
        "folder2/",
        "test.txt",
        "notes.md",
        "header.h",
        "folder2/folder/",
        "folder2/test",
        "folder2/folder/test",
    }
    expect_equal(actual, expected)


def test_search_file_filter(root: str):
    result = run_fb(["search", "Hello", "-p", r"\.txt$", "-d", ".", "-r", "-o", "out.txt"], root)
    ensure_success(result)
    actual = normalize_lines(os.path.join(root, "out.txt"))
    expected = [
        "test.txt",
        "    1: Hello world!",
        "    2: Hello cow!",
    ]
    expect_equal(actual, expected)


def test_find_alias(root: str):
    s1 = run_fb(["search", "Hello", "-p", r"\.txt$", "-d", ".", "-r", "-o", "search.log"], root)
    s2 = run_fb(["find", "Hello", "-p", r"\.txt$", "-d", ".", "-r", "-o", "find.log"], root)
    ensure_success(s1)
    ensure_success(s2)
    actual = normalize_lines(os.path.join(root, "find.log"))
    expected = normalize_lines(os.path.join(root, "search.log"))
    expect_equal(actual, expected)


def test_extract_groups(root: str):
    result = run_fb(["extract", r"Hello (\w+)!", "-p", r"\.txt$", "-d", ".", "-r", "-o", "out.txt"], root)
    ensure_success(result)
    actual = normalize_lines(os.path.join(root, "out.txt"))
    expected = [
        "test.txt",
        "    1:1: world",
        "    2:1: cow",
    ]
    expect_equal(actual, expected)


def test_extract_format_single_output_per_match(root: str):
    result = run_fb([
        "extract",
        r"(\w+)\s+(\w+)!",
        "-p",
        r"\.txt$",
        "-d",
        ".",
        "-r",
        "--format",
        "$1, $2",
        "-o",
        "out.txt",
    ], root)
    ensure_success(result)
    actual = normalize_lines(os.path.join(root, "out.txt"))
    expected = [
        "test.txt",
        "Hello, world",
        "Hello, cow",
        "Bye, pig",
    ]
    expect_equal(actual, expected)


def test_search_format_content_only(root: str):
    result = run_fb([
        "search",
        r"(Hello \w+!)",
        "-p",
        r"\.txt$",
        "-d",
        ".",
        "-r",
        "--format",
        ">$0<",
        "-o",
        "out.txt",
    ], root)
    ensure_success(result)
    actual = normalize_lines(os.path.join(root, "out.txt"))
    expected = [
        "test.txt",
        ">Hello world!<",
        ">Hello cow!<",
    ]
    expect_equal(actual, expected)

def test_search_deduplicates_lines(root: str):
    write_file(os.path.join(root, "same-line.txt"), "repeat repeat\n")

    result = run_fb([
        "search",
        r"repeat",
        "-p",
        r"^same-line\.txt$",
        "-d",
        ".",
        "-r",
        "-o",
        "out.txt",
    ], root)
    ensure_success(result)
    actual = normalize_lines(os.path.join(root, "out.txt"))
    expected = [
        "same-line.txt",
        "    1: repeat repeat",
    ]
    expect_equal(actual, expected)


def test_search_pattern_does_not_emit_directory_paths_without_content_hits(root: str):
    result = run_fb([
        "search",
        r"Hello",
        "-p",
        r"folder2",
        "-d",
        ".",
        "-r",
        "-o",
        "out.txt",
    ], root)
    ensure_success(result)
    actual = normalize_lines(os.path.join(root, "out.txt"))
    expect_equal(actual, [])


def test_list_format_paths(root: str):
    result = run_fb(["list", "-d", ".", "-r", "--format", "($0)", "-o", "out.txt"], root)
    ensure_success(result)
    actual = set(normalize_lines(os.path.join(root, "out.txt")))
    expected = {
        "(folder2/)",
        "(test.txt)",
        "(notes.md)",
        "(header.h)",
        "(folder2/folder/)",
        "(folder2/test)",
        "(folder2/folder/test)",
    }
    expect_equal(actual, expected)


def test_output_file_excluded(root: str):
    result = run_fb(["list", "-d", ".", "-r", "-o", "out-check.txt"], root)
    ensure_success(result)
    lines = normalize_lines(os.path.join(root, "out-check.txt"))
    expect_true(
        "out-check.txt" not in lines,
        "Output file path should not appear in command output",
        "\n".join(lines),
    )


def test_rename_groups(root: str):
    result = run_fb(["rename", "$1pp", "-p", r"^(.*)\.h$", "-d", ".", "-r", "-y", "-o", "out.txt"], root)
    ensure_success(result)
    expect_true(
        os.path.exists(os.path.join(root, "headerpp")) and not os.path.exists(os.path.join(root, "header.h")),
        "header.h renamed to headerpp",
        f"header.h exists={os.path.exists(os.path.join(root, 'header.h'))}, headerpp exists={os.path.exists(os.path.join(root, 'headerpp'))}",
    )


def test_replace_groups(root: str):
    result = run_fb([
        "replace",
        r"Hello (\w+)!",
        "Hi $1!",
        "-p",
        r"\.txt$",
        "-d",
        ".",
        "-r",
        "-y",
        "-o",
        "out.txt",
    ], root)
    ensure_success(result)
    with open(os.path.join(root, "test.txt"), "r", encoding="utf-8") as f:
        actual = f.read()
    expected = "Hi world!\nHi cow!\nBye pig!\n"
    expect_equal(actual, expected)


def test_copy_move_delete(root: str):
    r1 = run_fb(["copy", "$1_copy.txt", "-p", r"^(test)\.txt$", "-d", ".", "-r", "-y", "-o", "copy.txt"], root)
    ensure_success(r1)
    expect_true(
        os.path.exists(os.path.join(root, "test_copy.txt")),
        "test_copy.txt exists after copy",
        "test_copy.txt missing",
    )

    r2 = run_fb(["move", "$1_moved.md", "-p", r"^(notes)\.md$", "-d", ".", "-r", "-y", "-o", "move.txt"], root)
    ensure_success(r2)
    expect_true(
        os.path.exists(os.path.join(root, "notes_moved.md")) and not os.path.exists(os.path.join(root, "notes.md")),
        "notes.md moved to notes_moved.md",
        f"notes.md exists={os.path.exists(os.path.join(root, 'notes.md'))}, notes_moved.md exists={os.path.exists(os.path.join(root, 'notes_moved.md'))}",
    )

    r3 = run_fb(["delete", "-p", r".*_copy\.txt$", "-d", ".", "-r", "-y", "-o", "delete.txt"], root)
    ensure_success(r3)
    expect_true(
        not os.path.exists(os.path.join(root, "test_copy.txt")),
        "test_copy.txt removed by delete",
        "test_copy.txt still exists",
    )


def test_search_streaming_threshold_override(root: str):
    large_path = os.path.join(root, "large.txt")
    write_file(large_path, ("Alpha\n" * 2048) + "CrossChunkToken\n")

    result = run_fb(
        ["search", r"CrossChunkToken", "-p", r"\.txt$", "-d", ".", "-r", "-o", "out.txt"],
        root,
        env_overrides={
            "FILEBUDDY_STREAMING_THRESHOLD_BYTES": "1024",
            "FILEBUDDY_STREAM_CHUNK_SIZE": "64",
            "FILEBUDDY_STREAM_REGEX_OVERLAP": "32",
        },
    )
    ensure_success(result)
    actual = normalize_lines(os.path.join(root, "out.txt"))
    expect_true(
        "large.txt" in actual and any("CrossChunkToken" in line for line in actual),
        "Search finds matches when chunked reading is forced",
        "\n".join(actual),
    )

    boundary_file = os.path.join(root, "boundary.txt")
    boundary_text = "C" * 50 + "A" * 30 + "XYZ" + "B" * 30 + "D" * 50
    write_file(boundary_file, boundary_text)
    result_boundary = run_fb(
        ["search", r"A{30}XYZB{30}", "-p", r"^boundary\.txt$", "-d", ".", "-r", "-o", "boundary_out.txt"],
        root,
        env_overrides={
            "FILEBUDDY_STREAMING_THRESHOLD_BYTES": "1",
            "FILEBUDDY_STREAM_CHUNK_SIZE": "64",
            "FILEBUDDY_STREAM_REGEX_OVERLAP": "128",
        },
    )
    ensure_success(result_boundary)
    boundary_lines = normalize_lines(os.path.join(root, "boundary_out.txt"))
    expect_true(
        "boundary.txt" in boundary_lines and any("XYZ" in line for line in boundary_lines),
        "Search finds regex matches that span chunk boundaries",
        "\n".join(boundary_lines),
    )

def test_date_filters(root: str):
    old_path = os.path.join(root, "old.txt")
    middle_path = os.path.join(root, "middle.txt")
    today_path = os.path.join(root, "today.txt")

    write_file(old_path, "old\n")
    write_file(middle_path, "middle\n")
    write_file(today_path, "today\n")

    now = datetime.now()
    old_time = now - timedelta(days=3)
    middle_time = now - timedelta(days=1)
    today_time = now

    os.utime(old_path, (old_time.timestamp(), old_time.timestamp()))
    os.utime(middle_path, (middle_time.timestamp(), middle_time.timestamp()))
    os.utime(today_path, (today_time.timestamp(), today_time.timestamp()))

    pattern = r"^(old|middle|today)\.txt$"

    before_cutoff = (now - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")
    result_before = run_fb(["list", "-d", ".", "-r", "-p", pattern, "--before", before_cutoff, "-o", "before.txt"], root)
    ensure_success(result_before)
    before_lines = normalize_lines(os.path.join(root, "before.txt"))
    expect_equal(before_lines, ["old.txt"])

    after_cutoff = (now - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")
    result_after = run_fb(["list", "-d", ".", "-r", "-p", pattern, "--after", after_cutoff, "-o", "after.txt"], root)
    ensure_success(result_after)
    after_lines = set(normalize_lines(os.path.join(root, "after.txt")))
    expect_equal(after_lines, {"middle.txt", "today.txt"})

    result_today = run_fb(["list", "-d", ".", "-r", "-p", pattern, "--today", "-o", "today-filter.txt"], root)
    ensure_success(result_today)
    today_lines = normalize_lines(os.path.join(root, "today-filter.txt"))
    expect_equal(today_lines, ["today.txt"])

def test_exclude_pattern(root: str):
    result = run_fb([
        "list",
        "-d",
        ".",
        "-r",
        "-p",
        r".*",
        "--exclude",
        r"^test(\.txt)?$",
        "-o",
        "exclude.txt",
    ], root)
    ensure_success(result)

    actual = set(normalize_lines(os.path.join(root, "exclude.txt")))
    expected = {
        "folder2/",
        "notes.md",
        "header.h",
        "folder2/folder/",
    }
    expect_equal(actual, expected)

def test_search_sanitizes_control_chars(root: str):
    write_file(os.path.join(root, "noise.txt"), "A\x07B\n")

    result = run_fb(["search", r"A.B", "-p", r"^noise\.txt$", "-d", ".", "-r", "--nocolor", "-o", "out.txt"], root)
    ensure_success(result)

    actual = normalize_lines(os.path.join(root, "out.txt"))
    expect_equal(actual, ["noise.txt", "    1: A�B"])


def test_list_absolute_paths(root: str):
    result = run_fb(["list", "-d", ".", "-r", "--absolute", "-p", r"^test\.txt$", "-o", "out.txt"], root)
    ensure_success(result)

    actual = normalize_lines(os.path.join(root, "out.txt"))
    expected = [f"{normalize_path(root)}/test.txt"]
    expect_equal(actual, expected)


def run_test_case(test_case: TestCase) -> bool:
    with tempfile.TemporaryDirectory(prefix="filebuddy_test_") as temp_dir:
        setup_fixture(temp_dir)
        try:
            test_case.func(temp_dir)
            print(f"{test_case.test_id} {GREEN}PASS{RESET}")
            return True
        except TestFailure as e:
            print(f"{test_case.test_id} {RED}FAIL{RESET}")
            print("Expected:")
            print(e.expected)
            print("Actual:")
            print(e.actual)
            return False
        except Exception as e:
            print(f"{test_case.test_id} {RED}FAIL{RESET}")
            print("Expected:")
            print("Test completes without unhandled exceptions")
            print("Actual:")
            print(repr(e))
            return False


def main() -> int:
    if not os.path.exists(FB_PATH):
        print(f"Could not find fb.py at {FB_PATH}")
        return 1

    tests = [
        TestCase("T001", "list recursive output", test_list_recursive),
        TestCase("T002", "search with -p filter", test_search_file_filter),
        TestCase("T003", "find alias equals search", test_find_alias),
        TestCase("T004", "extract capture groups", test_extract_groups),
        TestCase("T004b", "extract format emits one line per match", test_extract_format_single_output_per_match),
        TestCase("T005", "search format applies to content", test_search_format_content_only),
        TestCase("T005b", "search emits each matching line once", test_search_deduplicates_lines),
        TestCase("T005c", "search does not emit directories for -p without content hits", test_search_pattern_does_not_emit_directory_paths_without_content_hits),
        TestCase("T006", "list format applies to paths", test_list_format_paths),
        TestCase("T007", "-o output file excluded", test_output_file_excluded),
        TestCase("T008", "rename with $1 groups", test_rename_groups),
        TestCase("T009", "replace with $1 groups", test_replace_groups),
        TestCase("T010", "copy move delete flow", test_copy_move_delete),
        TestCase("T011", "search with forced streaming read", test_search_streaming_threshold_override),
        TestCase("T012", "before/after/today date filters", test_date_filters),
        TestCase("T013", "exclude regex behaves as opposite of -p", test_exclude_pattern),
        TestCase("T014", "search sanitizes control characters", test_search_sanitizes_control_chars),
        TestCase("T015", "list supports absolute path output", test_list_absolute_paths),
    ]

    passed = 0
    for test_case in tests:
        if run_test_case(test_case):
            passed += 1

    total = len(tests)
    print(f"Summary: {passed}/{total} passed")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())

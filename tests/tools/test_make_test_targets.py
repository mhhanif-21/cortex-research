"""Memverifikasi forwarding target test dan pemeriksaan batas baris."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
HARNESS_SCRIPTS = {
    "core": PROJECT_ROOT / "scripts/ci/test_db.sh",
    "worker": PROJECT_ROOT / "scripts/ci/test_compute_worker_db.sh",
}


def create_docker_stub(directory: Path) -> Path:
    """Membuat executable Docker sementara yang hanya merekam argumen."""

    executable = directory / "docker"
    executable.write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        "with open(os.environ['DOCKER_ARG_LOG'], 'a', encoding='utf-8') as log:\n"
        "    log.write(json.dumps(sys.argv[1:]) + '\\n')\n"
        "if os.environ.get('FAIL_NETWORK_CREATE') and sys.argv[1:2] == ['network'] and sys.argv[2:3] == ['create']:\n"
        "    raise SystemExit(17)\n"
        "if os.environ.get('FAIL_DATABASE_START') and sys.argv[1:2] == ['run'] and '-d' in sys.argv:\n"
        "    raise SystemExit(19)\n"
        "if os.environ.get('FAIL_DATABASE_READY') and sys.argv[1:2] == ['exec']:\n"
        "    raise SystemExit(21)\n"
        "if os.environ.get('FAIL_PYTEST') and 'pytest' in sys.argv:\n"
        "    raise SystemExit(23)\n",
        encoding="utf-8",
    )
    executable.chmod(0o755)
    sleeper = directory / "sleep"
    sleeper.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    sleeper.chmod(0o755)
    return executable


def run_harness(
    tmp_path: Path,
    kind: str,
    arguments: list[str] | None = None,
    *,
    fail_network_create: bool = False,
    fail_database_start: bool = False,
    fail_database_ready: bool = False,
    fail_pytest: bool = False,
    run_suffix: str | None = None,
) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
    """Menjalankan harness dengan boundary Docker terkontrol dan merekam argumen."""

    bin_directory = tmp_path / "bin"
    bin_directory.mkdir(exist_ok=True)
    create_docker_stub(bin_directory)
    log_path = tmp_path / "docker-argv.jsonl"
    environment = os.environ.copy()
    environment["PATH"] = f"{bin_directory}{os.pathsep}{environment['PATH']}"
    environment["DOCKER_ARG_LOG"] = str(log_path)
    environment["RUN_SUFFIX"] = run_suffix or f"isolated-{kind}"
    for key, enabled in {
        "FAIL_NETWORK_CREATE": fail_network_create,
        "FAIL_DATABASE_START": fail_database_start,
        "FAIL_DATABASE_READY": fail_database_ready,
        "FAIL_PYTEST": fail_pytest,
    }.items():
        environment.pop(key, None)
        if enabled:
            environment[key] = "1"
    result = subprocess.run(
        ["bash", str(HARNESS_SCRIPTS[kind]), *(arguments or [])],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )
    calls = [json.loads(line) for line in log_path.read_text().splitlines()] if log_path.exists() else []
    return result, calls


@pytest.mark.parametrize("kind", ["core", "worker"])
def test_harness_defaults_keep_expected_suite_and_rm_containers(tmp_path, kind):
    """Memastikan target bawaan tetap tersedia dan seluruh container memakai --rm."""

    result, calls = run_harness(tmp_path, kind)
    assert result.returncode == 0, result.stderr
    db_run = next(call for call in calls if call[:2] == ["run", "--rm"])
    test_run = [call for call in calls if call[:2] == ["run", "--rm"]][1]
    assert "--name" in db_run
    expected = "../tests/core-service/" if kind == "core" else "../compute-worker/tests/"
    assert test_run[-1] == expected
    assert all(call[0] != "run" or "--rm" in call for call in calls)


@pytest.mark.parametrize("kind", ["core", "worker"])
def test_harness_forwards_many_paths_options_and_suffix_as_argv(tmp_path, kind):
    """Memastikan path, opsi, dan karakter shell dikirim sebagai argumen terpisah."""

    targets = [
        "../tests/e2e/first_case.py",
        "../tests/e2e/second case.py",
        "-k",
        "report and not slow",
        "--",
        "literal; touch SHOULD_NOT_EXIST",
    ]
    result, calls = run_harness(tmp_path, kind, targets)
    assert result.returncode == 0, result.stderr
    assert not (tmp_path / "SHOULD_NOT_EXIST").exists()
    test_run = [call for call in calls if call[:2] == ["run", "--rm"]][1]
    runner_index = test_run.index("pytest")
    assert test_run[runner_index + 1 :] == targets
    assert "test-db-net-isolated-" + kind in test_run
    assert any(
        argument.startswith("DATABASE_URL=")
        and f"cortex-test-db-isolated-{kind}" in argument
        for argument in test_run
    )


@pytest.mark.parametrize("kind", ["core", "worker"])
def test_suffix_collision_fails_without_removing_existing_resources(tmp_path, kind):
    """Memastikan kegagalan nama jaringan tidak menghentikan resource yang sudah ada."""

    result, calls = run_harness(tmp_path, kind, fail_network_create=True)
    assert result.returncode == 17
    assert calls == [["network", "create", f"test-db-net-isolated-{kind}"]]


@pytest.mark.parametrize("kind", ["core", "worker"])
def test_database_start_failure_only_removes_own_network(tmp_path, kind):
    """Nama container yang bentrok tidak boleh menghentikan container existing."""
    result, calls = run_harness(tmp_path, kind, fail_database_start=True)
    assert result.returncode == 19
    assert not any(call[0] in {"stop", "exec"} for call in calls)
    assert calls[-1] == ["network", "rm", f"test-db-net-isolated-{kind}"]


@pytest.mark.parametrize("kind", ["core", "worker"])
def test_readiness_failure_cleans_database_and_network_without_pytest(tmp_path, kind):
    """Database yang tidak siap dibersihkan dan tidak diteruskan ke pytest."""
    result, calls = run_harness(tmp_path, kind, fail_database_ready=True)
    assert result.returncode == 1
    assert len([call for call in calls if call[0] == "exec"]) == 30
    assert not any("pytest" in call for call in calls)
    assert calls[-2:] == [
        ["stop", f"cortex-test-db-isolated-{kind}"],
        ["network", "rm", f"test-db-net-isolated-{kind}"],
    ]


@pytest.mark.parametrize("kind", ["core", "worker"])
def test_pytest_failure_preserves_exit_code_and_cleans_resources(tmp_path, kind):
    """Kegagalan pytest tetap diteruskan setelah cleanup resource invocation."""
    result, calls = run_harness(tmp_path, kind, fail_pytest=True)
    assert result.returncode == 23
    assert calls[-2:] == [
        ["stop", f"cortex-test-db-isolated-{kind}"],
        ["network", "rm", f"test-db-net-isolated-{kind}"],
    ]


@pytest.mark.parametrize("kind", ["core", "worker"])
def test_invalid_suffix_is_rejected_before_any_docker_call(tmp_path, kind):
    """Suffix yang memuat pemisah shell ditolak sebelum resource dibuat."""
    result, calls = run_harness(tmp_path, kind, run_suffix="invalid; command")
    assert result.returncode == 2
    assert calls == []


def write_lines(path: Path, count: int, *, trailing_newline: bool = True) -> None:
    """Membuat berkas sumber sementara dengan jumlah baris yang ditentukan."""

    path.parent.mkdir(parents=True, exist_ok=True)
    content = "value\n" * count
    if not trailing_newline and count:
        content = "value\n" * (count - 1) + "value"
    path.write_text(content, encoding="utf-8")


def run_line_checker(
    root: Path, *, include_backend_tests: bool = False
) -> subprocess.CompletedProcess[str]:
    """Menjalankan pemeriksa baris terhadap root uji tanpa mengakses repo lain."""

    arguments = [
        sys.executable,
        str(PROJECT_ROOT / "scripts/ci/check_line_limits.py"),
        "--root",
        str(root),
    ]
    if include_backend_tests:
        arguments.append("--include-backend-tests")
    return subprocess.run(
        arguments,
        capture_output=True,
        text=True,
        check=False,
    )


def test_line_checker_enforces_limits_and_skips_generated_files(tmp_path):
    """Memastikan source backend 350, client 600 baris, dan pengecualian generator."""

    write_lines(tmp_path / "core-service/src/within_limit.py", 350, trailing_newline=False)
    write_lines(tmp_path / "contracts/over_limit.py", 351, trailing_newline=False)
    write_lines(tmp_path / "client/lib/over_limit.dart", 601)
    write_lines(tmp_path / "persistence/ignored.generated.py", 900)
    write_lines(tmp_path / "client/lib/generated.g.dart", 900)
    write_lines(tmp_path / "client/build/generated.dart", 900)

    result = run_line_checker(tmp_path)
    assert result.returncode == 1
    assert "contracts/over_limit.py: 351 baris melebihi batas 350" in result.stderr
    assert "client/lib/over_limit.dart: 601 baris melebihi batas 600" in result.stderr
    assert "ignored.generated.py" not in result.stderr
    assert "generated.g.dart" not in result.stderr
    assert "client/build" not in result.stderr


def test_line_checker_accepts_limit_boundaries(tmp_path):
    """Memastikan batas backend dan client dihitung hingga baris tanpa newline akhir."""

    write_lines(tmp_path / "persistence/job_queue_enqueue.py", 350, trailing_newline=False)
    write_lines(tmp_path / "client/test/widget_test.dart", 600, trailing_newline=False)

    result = run_line_checker(tmp_path)
    assert result.returncode == 0, result.stderr
    assert "Batas baris backend dan client terpenuhi." in result.stdout


def test_backend_tests_are_checked_only_when_explicitly_requested(tmp_path):
    """Memastikan source test lama opsional dan dapat diperiksa secara ketat."""

    write_lines(tmp_path / "core-service/tests/legacy_test.py", 351)

    default_result = run_line_checker(tmp_path)
    strict_result = run_line_checker(tmp_path, include_backend_tests=True)
    assert default_result.returncode == 0, default_result.stderr
    assert strict_result.returncode == 1
    assert "core-service/tests/legacy_test.py: 351 baris melebihi batas 350" in strict_result.stderr

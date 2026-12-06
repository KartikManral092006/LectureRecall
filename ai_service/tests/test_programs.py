import sys

import pytest

from ai_service.programs import ProgramFailedError, run_program


def test_run_program_returns_when_the_program_succeeds() -> None:
    run_program([sys.executable, "-c", "print('done')"])


def test_run_program_reports_exit_code_and_stderr_when_the_program_fails() -> None:
    failing = "import sys; sys.stderr.write('no such file'); sys.exit(3)"

    with pytest.raises(ProgramFailedError, match="exit code 3: no such file"):
        run_program([sys.executable, "-c", failing])


def test_run_program_stops_the_program_when_it_runs_past_the_timeout() -> None:
    sleeping = "import time; time.sleep(10)"

    with pytest.raises(ProgramFailedError, match="did not finish within 0.2 seconds"):
        run_program([sys.executable, "-c", sleeping], timeout_seconds=0.2)

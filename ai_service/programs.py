import subprocess

MAX_STDERR_CHARACTERS = 1000
PROGRAM_TIMEOUT_SECONDS = 3600.0


class ProgramFailedError(RuntimeError):
    pass


def run_program(arguments: list[str], timeout_seconds: float = PROGRAM_TIMEOUT_SECONDS) -> None:
    try:
        result = subprocess.run(
            arguments, capture_output=True, text=True, check=False, timeout=timeout_seconds
        )
    except subprocess.TimeoutExpired as error:
        raise ProgramFailedError(
            f"{arguments[0]} did not finish within {timeout_seconds:g} seconds"
        ) from error
    if result.returncode != 0:
        details = result.stderr.strip()[-MAX_STDERR_CHARACTERS:]
        raise ProgramFailedError(
            f"{arguments[0]} failed with exit code {result.returncode}: {details}"
        )

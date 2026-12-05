import subprocess

MAX_STDERR_CHARACTERS = 1000


class ProgramFailedError(RuntimeError):
    pass


def run_program(arguments: list[str]) -> None:
    result = subprocess.run(arguments, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        details = result.stderr.strip()[-MAX_STDERR_CHARACTERS:]
        raise ProgramFailedError(
            f"{arguments[0]} failed with exit code {result.returncode}: {details}"
        )

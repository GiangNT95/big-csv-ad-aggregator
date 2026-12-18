"""Errors that end a run with a one-line message and a defined exit code (contracts/cli.md → Exit codes)."""


class AggregatorError(Exception):
    """Base class: `message` is printed as `error: <message>` and the process exits with `exit_code`."""

    exit_code = 2

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class InputError(AggregatorError):
    """The input file or the command-line options are unusable."""

    exit_code = 1


class OutputError(AggregatorError):
    """The output folder cannot be created or written."""

    exit_code = 2


class ErrorRateExceeded(AggregatorError):
    """The rejected-row rate is above --max-error-rate: the export is probably broken."""

    exit_code = 1

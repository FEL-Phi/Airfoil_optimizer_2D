import sys
from contextlib import contextmanager
from pathlib import Path


class TeeStream:
    """Schreibt gleichzeitig in Konsole und LOG-Datei."""

    def __init__(self, console, log_file):
        self.console = console
        self.log_file = log_file

    def write(self, text):
        self.console.write(text)
        self.log_file.write(text)

        self.console.flush()
        self.log_file.flush()

        return len(text)

    def flush(self):
        self.console.flush()
        self.log_file.flush()


@contextmanager
def capture_console(log_path):
    """Dokumentiert Konsolen- und Fehlerausgaben in einer Datei."""

    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    original_stdout = sys.stdout
    original_stderr = sys.stderr

    with log_path.open(
        "a",
        encoding="utf-8",
        buffering=1,
    ) as log_file:
        sys.stdout = TeeStream(original_stdout, log_file)
        sys.stderr = TeeStream(original_stderr, log_file)

        try:
            yield
        finally:
            sys.stdout = original_stdout
            sys.stderr = original_stderr
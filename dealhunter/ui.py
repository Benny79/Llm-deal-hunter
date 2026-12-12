"""Tiny terminal helpers: colours and a step-by-step progress bar."""
import sys

TTY = sys.stdout.isatty()


def c(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if TTY else text


def green(t): return c(t, "32")
def yellow(t): return c(t, "33")
def red(t): return c(t, "31")
def dim(t): return c(t, "2")
def bold(t): return c(t, "1")


class Progress:
    """Shows `[#####-----] 3/6 label`. Redraws in place on a terminal and
    prints one line per step otherwise (logs, systemd)."""

    def __init__(self, total: int, title: str = "", width: int = 24):
        self.total = max(1, total)
        self.done = 0
        self.width = width
        if title:
            print(bold(title))

    def _bar(self, label: str) -> str:
        filled = int(self.width * self.done / self.total)
        bar = "#" * filled + "-" * (self.width - filled)
        return f"[{bar}] {self.done}/{self.total} {label}"

    def step(self, label: str) -> None:
        """Announce the step that is starting."""
        line = self._bar(label)
        if TTY:
            sys.stdout.write("\r\033[K" + line)
            sys.stdout.flush()
        else:
            print(line)

    def advance(self, label: str = "") -> None:
        self.done = min(self.total, self.done + 1)
        if label:
            self.step(label)

    def finish(self, label: str = "Done") -> None:
        self.done = self.total
        line = self._bar(label)
        if TTY:
            sys.stdout.write("\r\033[K" + line + "\n")
            sys.stdout.flush()
        else:
            print(line)

    def note(self, text: str) -> None:
        """Print a line without breaking the bar."""
        if TTY:
            sys.stdout.write("\r\033[K")
        print(text)

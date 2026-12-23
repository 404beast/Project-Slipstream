"""build_game.py: how many files at once, and going on after the compiler ran out of memory.

    python scripts/test/build_game_memory.py
"""
import contextlib
import io
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/player"))
import build_game as b  # noqa: E402

assert [b.default_jobs(16, gb) for gb in (1, 6, 15.7, 28, 60)] == [1, 1, 5, 10, 16]
assert 0 < b.free_memory_gb() < 4096
with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
    b.LOG = Path(d) / "log.txt"
    with open(b.LOG, "w", encoding="utf-8", errors="replace") as log:
        x = b.Builder(log)

        def step(text, code, **kw):
            return x.run(sys.executable, "-c", f"print({text!r}); raise SystemExit({code})", env=None, **kw)
        assert step("LLVM ERROR: out of memory", 1, retry=True) is False
        assert step("fine", 0, retry=True) is True
        for text, kw in (("error: expected ';'", {"retry": True}), ("LLVM ERROR: out of memory", {})):
            try:        # an earlier step's message must not count
                step(text, 1, **kw)
                raise AssertionError("went on after a real failure")
            except SystemExit as e:
                assert "That step failed" in str(e)
print("PASS")

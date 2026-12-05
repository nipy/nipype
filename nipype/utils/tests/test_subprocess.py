import os
import shlex
import subprocess
import sys
from types import SimpleNamespace

from .. import subprocess as nsub


def test_windows_stream_output(tmp_path, monkeypatch):
    """Read both pipes without using select on Windows pipe descriptors."""
    child = tmp_path / "stream_child.py"
    child.write_text(
        "import sys\n"
        "print('start', flush=True)\n"
        "sys.stderr.write('x' * 100_000 + '\\n')\n"
        "sys.stderr.flush()\n"
        "sys.stdout.write('y' * 10_000 + '\\nlast stdout')\n"
        "sys.stderr.write('last stderr')\n"
        "raise SystemExit(7)\n",
        encoding="utf-8",
    )
    argv = [sys.executable, str(child)]
    cmdline = subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)
    runtime = SimpleNamespace(
        cwd=str(tmp_path), cmdline=cmdline, environ=os.environ.copy()
    )

    def select_on_pipes(*args):
        raise OSError(10038, "A socket is required")

    monkeypatch.setattr(nsub, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(nsub.select, "select", select_on_pipes)
    result = nsub.run_command(runtime, output="stream")

    assert result.stdout.splitlines() == ["start", "y" * 10_000, "last stdout"]
    assert result.stderr.splitlines() == ["x" * 100_000, "last stderr"]
    assert "last stdout" in result.merged and "last stderr" in result.merged
    assert result.returncode == 7

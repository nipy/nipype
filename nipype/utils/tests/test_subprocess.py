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
        "sys.stdout.buffer.write(b'start\\r\\n'); sys.stdout.flush()\n"
        "sys.stderr.buffer.write(b'x' * 100_000 + b'\\r\\n')\n"
        "sys.stderr.flush()\n"
        "sys.stdout.buffer.write(b'y' * 10_000 + b'\\r\\nlast stdout\\r')\n"
        "sys.stderr.buffer.write(b'last stderr')\n"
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

    assert result.stdout == "start\n" + "y" * 10_000 + "\nlast stdout\r"
    assert result.stderr == "x" * 100_000 + "\nlast stderr"
    assert "last stdout" in result.merged and "last stderr" in result.merged
    assert result.returncode == 7

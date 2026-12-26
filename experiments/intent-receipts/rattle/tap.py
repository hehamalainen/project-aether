"""Measurement-only relay, invoked by the copy of the server in the test lab."""
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile


def install(trial):
    product = trial / "product"
    folder = trial / "instrumented"
    folder.mkdir()
    (folder / "frames").mkdir()
    for name in ("server-pg", "cli"):
        shutil.copy2(product / name, folder / name)
    relay = folder / "receipt-engine"
    command = os.fsencode(sys.executable)
    if b"\n" in command or b" " in command:
        raise ValueError("use a Python executable without whitespace")
    relay.write_bytes(b"#!" + command + b" -I\n" + Path(__file__).read_bytes())
    relay.chmod(0o700)
    return folder


if __name__ == "__main__":
    home = Path(__file__).resolve().parent
    request = sys.stdin.buffer.read()
    path = home.parent / "product/receipt-engine"
    result = sp.run([path], input=request, stdout=sp.PIPE, check=True, env={}, timeout=13)
    # The relay never consults another classifier. Save the two byte streams
    # as returned. Comparison happens after the workload is over.
    capture = Path(tempfile.mkdtemp(dir=home / "frames"))
    (capture / "input").write_bytes(request)
    (capture / "output").write_bytes(result.stdout)
    sys.stdout.buffer.write(result.stdout)

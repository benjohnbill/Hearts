"""Run Hearts (Debug) once from Xcode, then run python3 tests/N01/connect.py [UDID].

Use a Python environment with contracts/core/requirements.txt installed.
The K01 receiver and its per-launch credentials live only for these checks.
"""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryFile
from time import monotonic, sleep
from datetime import datetime

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests.receiver.client_api import ClientAPI

CORE = ROOT / "contracts/core"
APP = "com.benjohnbill.Hearts"


def launch(device, api, credential):
    env = {**os.environ, "SIMCTL_CHILD_HEARTS_K01_PORT": str(api.server.server_port),
           "SIMCTL_CHILD_HEARTS_K01_SESSION": credential}
    command = ["xcrun", "simctl", "launch", "--terminate-running-process", "--console", device, APP]
    with TemporaryFile() as log, subprocess.Popen(command, stdout=log, env=env) as process:
        try:
            deadline = monotonic() + 20
            while monotonic() < deadline:
                lines = os.pread(log.fileno(), 16384, 0).decode(errors="replace").splitlines()
                for line in lines:
                    if line.startswith("Hearts K01: "):
                        return line.removeprefix("Hearts K01: ")
                if process.poll() is not None:
                    break
                sleep(0.1)
            raise TimeoutError(f"No reply from the Debug app ({len(api.requests)} requests)")
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()


def check(device, authorized):
    now = datetime.fromisoformat("2027-01-11T11:02:00+09:00")
    authority = json.loads((CORE / "authority.json").read_text())
    proposal = json.loads((CORE / "accepted.json").read_text())["corrected"]
    credential = secrets.token_urlsafe()
    with ClientAPI(now, authority, credentials={credential: "phone-1"}) as api:
        api.publish(proposal)
        result = launch(device, api, credential if authorized else secrets.token_urlsafe())

    path = "/v1/proposals/p42"
    requests = [(r.method, r.path, r.status) for r in api.requests]
    if not authorized:
        assert requests == [("GET", path, 403)] and result == "HTTP 403", (requests, result)
        print("PASS  Unknown session: GET 403, no POST")
        return

    assert requests == [("GET", path, 200), ("POST", path + "/responses", 200)], (requests, result)
    assert result == "received" and len(api.responses) == 1
    decision = api.responses[api.requests[-1].response_id]
    assert decision[0] == (("p42", 2), "edit", "displayed_change")
    assert decision[3] == {"end": "2027-01-12T18:00:00+09:00"}
    print("PASS  H03 GET 200, H04 edit POST 200, matching receipt received")


if __name__ == "__main__":
    device = sys.argv[1] if len(sys.argv) > 1 else "booted"
    check(device, authorized=False)
    check(device, authorized=True)

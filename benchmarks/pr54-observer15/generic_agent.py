"""Harbor external agent for AWO PR #54. The official verifier stays in Harbor."""

import hashlib
import json
import os
from pathlib import Path
import shlex
import tempfile

from awotest import v5

INSTALL = Path("/opt/mp")
TOOLS = """set -eu
export PATH=/opt/mp/bin:/opt/mp/cli/codex-path:$PATH
export CODEX_HOME=/opt/mp/home
export XDG_CONFIG_HOME=/opt/mp/config
"""


def shell(workdir, script):
    return TOOLS + "cd " + shlex.quote(workdir) + "\n" + script


class Agent(v5.Direct):
    @staticmethod
    def name():
        return "awo-pr54-observer"

    async def setup(self, environment):
        await environment.upload_file(
            Path(os.environ["SUITE54_BUNDLE"]), "/tmp/awo54.tar"
        )
        result = await environment.exec(
            shell(
                os.environ["SUITE54_CWD"],
                """
mkdir -p /opt/mp
tar -xf /tmp/awo54.tar --no-same-owner -C /opt/mp
rm -f /tmp/awo54.tar
if ! command -v git >/dev/null || ! command -v python3 >/dev/null || ! command -v bash >/dev/null; then
    apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends git python3 bash
fi
python3 -c 'import sys, sqlite3; assert sys.version_info >= (3, 11)'
if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    git init -q -b main
    git add .
    git -c user.name=AWOTest -c user.email=bench@example.invalid commit -qm baseline --allow-empty
fi
test "$(git rev-parse --show-toplevel)" = "$(pwd)"
mkdir -p /usr/local/bin
ln -s /opt/mp/bin/awo /usr/local/bin/awo
ln -s /opt/mp/cli/bin/codex /usr/local/bin/codex
/bin/bash -lc 'test "$(awo --version)" = "awo 0.0.14rc16" &&
    test "$(codex --version)" = "codex-cli 0.177.4"'
""",
            )
        )
        if result.return_code:
            raise RuntimeError(
                "Task setup failed: " + (result.stderr or result.stdout or "")[-1600:]
            )

    async def run(self, instruction, environment, context):
        workdir = os.environ["SUITE54_CWD"]
        commit = os.environ["SUITE54_PIN"]
        if os.environ["SUITE54_CHECK"] == "1":
            context.metadata = {"ready": True, "awo_commit": commit, "cwd": workdir}
            return
        prompt = v5.passive.INTRO
        if workdir != "/app":
            prompt = prompt.replace(
                "The project workspace is /app.", f"The project workspace is {workdir}."
            )
        prompt += instruction
        auth = Path(os.environ["SUITE54_AUTH"])
        with tempfile.TemporaryDirectory() as local:
            prompt_file = Path(local) / "prompt"
            prompt_file.write_bytes(prompt.encode())
            await environment.upload_file(prompt_file, str(INSTALL / "prompt"))
            await environment.upload_file(auth, str(INSTALL / "home/auth.json"))
            try:
                receipt = await environment.exec(
                    shell(
                        workdir,
                        "chmod 600 /opt/mp/home/auth.json\npython3 -I /opt/mp/inside54.py",
                    )
                )
                if receipt.return_code:
                    raise RuntimeError(
                        "Container runner could not produce an execution receipt"
                    )
                context.metadata = dict(
                    json.loads(receipt.stdout),
                    awo_commit=commit,
                    cwd=workdir,
                    instruction_sha256=hashlib.sha256(instruction.encode()).hexdigest(),
                    prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
                )
                # Persist genuine OAuth rotations for the next sequential trial.
                try:
                    check = await environment.exec(
                        "test -f /opt/mp/home/auth.json && test ! -L /opt/mp/home/auth.json "
                        "&& test $(stat -c %s /opt/mp/home/auth.json) -lt 65536"
                    )
                    if check.return_code == 0:
                        candidate = Path(local) / "auth.json"
                        await environment.download_file(
                            "/opt/mp/home/auth.json", candidate
                        )
                        old = json.loads(auth.read_text()).get("tokens") or {}
                        new = json.loads(candidate.read_text()).get("tokens") or {}
                        if old.get("account_id") == new.get("account_id") and all(
                            isinstance(new.get(key), str) and new[key]
                            for key in ("access_token", "refresh_token", "id_token")
                        ):
                            temporary = auth.with_name("rotated.json")
                            try:
                                fd = os.open(
                                    temporary,
                                    os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                                    0o600,
                                )
                                with os.fdopen(fd, "wb") as stream:
                                    stream.write(candidate.read_bytes())
                                temporary.replace(auth)
                            finally:
                                temporary.unlink(missing_ok=True)
                except (OSError, RuntimeError, ValueError):
                    context.metadata["auth_refresh_unavailable"] = True
            finally:
                await environment.exec(
                    "rm -f /opt/mp/home/auth.json /opt/mp/codex-stderr"
                )

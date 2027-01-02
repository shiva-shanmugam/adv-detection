"""Private loopback service for the macOS application."""

import argparse
import os
import socket
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from adv_detection.api import DIST, create_app
from adv_detection.collection import check


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path)
    parser.add_argument("--runs", type=Path)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    os.umask(0o077)
    if options.check:
        import llama_cpp

        assert llama_cpp.Llama and (DIST / "index.html").is_file()
        with TemporaryDirectory() as temp:
            results = check(DIST.parents[1] / "rules", Path(temp))
            if not results or any(row["misses"] or row["flags"] for row in results):
                raise RuntimeError("bundled rule check failed")
        print("desktop service check passed")
        return
    if not options.runs:
        parser.error("--runs is required")
    root = options.runs.resolve()
    app = create_app(root=root, model_path=options.model or root / ".no-model")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

        class Server(uvicorn.Server):
            async def startup(self, sockets=None):
                await super().startup(sockets)
                if self.started:
                    print(f"http://127.0.0.1:{port}/", flush=True)

        config = uvicorn.Config(
            app, host="127.0.0.1", port=port, proxy_headers=False, access_log=False, ws="none"
        )
        try:
            Server(config).run(sockets=[sock])
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

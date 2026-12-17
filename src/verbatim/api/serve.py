"""Start the service: python -m verbatim.api.serve

VERBATIM_HOST (default 127.0.0.1) and VERBATIM_PORT (default 8000) say where it listens. It runs
with one worker, because the limits are kept in the memory of the process (ADR 0013).
"""

import logging
import os
import sys

import uvicorn

from verbatim.api.app import create_app
from verbatim.api.engine import PipelineEngine
from verbatim.config import ConfigError, load_limits
from verbatim.observability.tracing import setup_tracing


def main() -> int:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    log = logging.getLogger("verbatim.api")
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    print("traces are exported" if setup_tracing(os.environ) else "traces are not exported")
    try:
        app = create_app(PipelineEngine.load(), load_limits(os.environ))
    except ConfigError as error:
        print(error, file=sys.stderr)
        return 1
    host = os.environ.get("VERBATIM_HOST", "127.0.0.1")
    # The access log of uvicorn has the address of each client, which is personal data.
    port = int(os.environ.get("VERBATIM_PORT", "8000"))
    uvicorn.run(app, host=host, port=port, workers=1, access_log=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())

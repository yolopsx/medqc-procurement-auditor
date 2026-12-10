import sys

from .server import serve

def _parse_port(argv: list[str]) -> int | None:
    if "--port" in argv:
        idx = argv.index("--port")
        if idx + 1 < len(argv):
            return int(argv[idx + 1])
    for arg in argv:
        if arg.startswith("--port="):
            return int(arg.split("=", 1)[1])
    return None


raise SystemExit(serve(_parse_port(sys.argv[1:])))

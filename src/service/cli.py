"""`python main.py service <command>`: the service's commands.

service run [--port 8000]   the API (`make serve`; Docker: `docker compose up`)
service bench [--passes 3]  the latency and cost benchmark (`make bench`; `--label v6`
                            writes evals/service/v6.json)
service demo [--pitch]      a narrated walk through the service, for a talk (`make demo`;
                            `make pitch`: the four scenes of the five-minute pitch)
"""

import logging
import sys


def main(argv: list[str]) -> int:
    command, rest = (argv[0], argv[1:]) if argv else ("run", [])
    logging.getLogger().setLevel(logging.WARNING)  # the service logs its own JSON lines
    if command == "bench":
        from service.bench import main as bench

        return bench(rest)
    if command == "demo":
        from service.demo import main as demo

        return demo(rest)
    if command == "alert-demo":
        import asyncio

        from dotenv import load_dotenv

        from service.bench import alert_demo

        load_dotenv()
        print(asyncio.run(alert_demo()))
        return 0
    if command == "run":
        import uvicorn

        port = int(rest[rest.index("--port") + 1]) if "--port" in rest else 8000
        uvicorn.run("service.app:app", host="127.0.0.1", port=port)
        return 0
    print(__doc__, file=sys.stderr)
    return 2

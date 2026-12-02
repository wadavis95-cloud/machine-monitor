"""Launch the read-only Machine Monitor MCP server over stdio."""

import logging
import sys

from assistant.mcp_server import create_server


def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    server = create_server()
    logging.getLogger(__name__).info("Starting Machine Monitor MCP over stdio")
    server.run(transport="stdio")


if __name__ == "__main__":
    main()

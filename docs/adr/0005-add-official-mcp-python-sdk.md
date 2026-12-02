# Add the official MCP Python SDK

On 2026-12-01, the user approved adding the official `mcp` Python SDK for the
phase 1 server. It handles tool discovery, schemas, results, and stdio, and
provides a client we can use in tests. The server calls our existing maintenance
tools. Pin the tested release in the runtime requirements when implementing
phase 1. This adds an upstream dependency whose compatibility we verify with
client tests and a local launch check.
[SDK](https://github.com/modelcontextprotocol/python-sdk) · [Design](../superpowers/specs/2026-12-01-mcp-server-design.md)

## Considered Options

- **Implement MCP ourselves.** Fewer dependencies, with ongoing work to maintain
  message handling, schemas, and client compatibility.
- **Keep the existing LangChain tools alone.** Fits the built-in assistant.
  Outside MCP clients still need a server that publishes those operations.

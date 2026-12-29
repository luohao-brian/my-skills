# My Knowledge Wiki MCP

The read-only MCP server connects to the Knowledge API on the same machine. The local skill and the ChatGPT connector use the same eight `wiki_*` tools. Article links open the Web Key protected site.

```text
ChatGPT -> managed tunnel ---------------------+
Remote skill -> SSH stdio forwarding ----------+--> 127.0.0.1:8080/mcp
Host skill -> loopback ------------------------+             |
                                                             v
                                             127.0.0.1:8765 (API Key)
```

Set `MY_KNOWLEDGE_WIKI_API_URL=http://127.0.0.1:8765` in the private service configuration. Supply `MY_KNOWLEDGE_WIKI_API_KEY` to the adapter from the managed secret store. The backend paths start at the server root. The backend checks the key and scopes for business requests.

The managed deployment uses `MY_KNOWLEDGE_WIKI_MCP_AUTH=none` on loopback with `MCP_PUBLIC_ENABLED=false`. Access to this listener requires a local process, an authorized SSH connection or the configured ChatGPT tunnel. Keep the MCP listener and backend off the public proxy. A Web Key controls browser access separately.

Clients send JSON-RPC to `POST /mcp`. The adapter supports stateless discovery, legacy initialization, tool listing and tool calls. For a live check, call `wiki_search` with keyword mode and a limit of one, then pass the returned article ID to `wiki_article` and compare revisions. The local `/healthz` endpoint only checks the adapter.

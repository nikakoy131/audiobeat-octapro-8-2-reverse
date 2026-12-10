"""octapro engine: the Python core as a sidecar process behind a JSON-RPC 2.0 line protocol.

See specs/001-desktop-app-foundation/contracts/engine-api.md (api_version 1). The engine reads
requests from stdin and writes replies and events to stdout, one compact JSON object per line;
logs go to stderr only. It builds packets only through `octapro.protocol.packet`.
"""

API_VERSION = 1

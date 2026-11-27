# MCP server

Shopora's MCP server lets any Model Context Protocol client (Claude Desktop, an IDE, another
agent) search the fashion catalog without database credentials or SQL access. It lives in
`backend/mcp/` and follows ADR-008: tools call the same `backend.app.services` functions as the
REST routes, so filtering, ranking and review ordering exist in one place.

| File | Role |
| --- | --- |
| `backend/mcp/tools.py` | Validated, bounded operations over the service layer. No MCP types. |
| `backend/mcp/server.py` | FastMCP server: registers the tools, opens one session per call, picks the transport. |
| `backend/tests/test_mcp_server.py` | Protocol-level tests with a real in-memory MCP client. |

## Tools

The catalog tools are read-only (`readOnlyHint: true`) and return JSON. Prices are always historical
observations from the dataset, never live offers or stock (ADR-005).

| Tool | Arguments (limits) | Returns |
| --- | --- | --- |
| `search_products` | `query` (≤200 chars), `category`, `store`, `min_price`, `max_price`, `min_rating` (0–5), `sort`, `page`, `page_size` (≤24) | Page of product summaries, `total`, `pages` |
| `get_product_details` | `parent_asin` | Description (≤2000 chars), up to 12 features, categories; `found: false` if unknown |
| `get_product_reviews` | `parent_asin`, `sort` (`helpful`/`recent`/`rating`), `page`, `limit` (≤25) | Reviews (body ≤1500 chars), `total_reviews`, untrusted-content note |
| `semantic_search_products` | `query` (1–200 chars), `mode` (`hybrid`/`vector`/`lexical`), `limit` (≤30) | Ranked product summaries with fusion `score` |
| `get_catalog_filters` | none | Valid categories and stores with counts, price and rating bounds |

`sort` for `search_products` is one of `relevance`, `rating`, `price_asc`, `price_desc`, `reviews`.

### Safety properties

- **Untrusted input.** Arguments come from a model. Identifiers must match
  `^[A-Za-z0-9_-]{1,32}$`, text is whitespace-normalised and length-capped, numeric filters are
  range-checked, and an inverted price range is rejected. Violations return a tool error before
  any query runs. There is no free-form SQL anywhere.
- **Bounded work.** Page size, review count, retrieval limit and text lengths have hard ceilings.
- **Review text is data.** Reviews are customer-written. The result carries an explicit note,
  and bodies are truncated, so a review that says "ignore previous instructions" is just content.
- **Stateless.** Each call opens and closes its own database session.
- **Clear degradation.** Without a vector index or embedding model, `semantic_search_products`
  returns a tool error naming the cause. `mode="lexical"` still works without a vector index.

## Account tools (preferences and cart)

These act for one signed-in person. Start the server with `SHOPORA_MCP_TOKEN` set to a token
from `POST /api/auth/login`. The token is verified on every call, so it expires; without it
these tools refuse and the catalog tools still work. A model never supplies a user id.

| Tool | Effect |
| --- | --- |
| `get_user_preferences` | Read saved preferences (read-only) |
| `set_user_preference` | Save one whitelisted preference; list values are added to |
| `view_cart` | The cart with historical prices (read-only) |
| `prepare_cart_action` | Propose `add`, `remove`, `set_quantity` or `clear`. **Changes nothing.** Returns `action_id`, a preview and a single-use `approval_token` |
| `commit_cart_action` | Apply a prepared change once, with the id and token. Annotated destructive so a compliant client asks the person first |
| `cancel_cart_action` | Withdraw a prepared change |

The cart rules are the ones the chat flow uses (ADR-020): the token is bound to the user,
expires, and is stored only as a hash; a replay does not apply twice; another user cannot
commit or cancel the action. Over MCP the human gate is the client's own tool prompt (ADR-029);
the dashboard chat is the stricter path.

```bash
set SHOPORA_MCP_TOKEN=<token from /api/auth/login>
python -m backend.mcp.server
```

## The agents use this layer

The Catalog and Review agents call these tools in process (ADR-026), so their searches get the
same validation and bounds as an external client. The evaluation harness exercises the real
server through an MCP client.

## Running it

Install the dependency (it is pinned in `pyproject.toml`), then start the server from the repo
root with your virtualenv active:

```bat
python -m pip install -e ".[dev]"
python -m backend.mcp.server
```

```bash
python -m backend.mcp.server                    # stdio, for local MCP clients
python -m backend.mcp.server --transport http   # streamable HTTP on 127.0.0.1:8765
```

The HTTP transport binds to `127.0.0.1` by default and has no authentication. Do not expose it
beyond localhost until Phase 8 adds identity.

PostgreSQL must be running, and `DATABASE_URL` comes from `.env` (read from the working
directory) or from the environment.

### Claude Desktop

Add this to `claude_desktop_config.json` (Windows paths shown; adjust the database URL port):

```json
{
  "mcpServers": {
    "shopora": {
      "command": "C:\\path\\to\\shopping assistant\\.venv\\Scripts\\python.exe",
      "args": ["-m", "backend.mcp.server"],
      "env": {
        "DATABASE_URL": "postgresql+psycopg://shopora:shopora_dev@localhost:5432/shopora"
      }
    }
  }
}
```

The project is installed in editable mode, so `backend` imports without a working directory.
Restart Claude Desktop, then ask for "running shoes under $60 with good reviews".

### Inspecting it

```bash
npx @modelcontextprotocol/inspector python -m backend.mcp.server
```

## Verification

- `backend/tests/test_mcp_server.py`: discovery, annotations (only `commit_cart_action` is
  destructive), argument rejection, truncation, the untrusted-review note, degradation without a
  vector index, and the refusal of account tools without a user.
- `backend/tests/test_mcp_account_tools.py` (needs `SHOPORA_TEST_DATABASE_URL`): preferences,
  prepare leaves the cart unchanged, commit applies once, a replay does not apply twice, a wrong
  token, another user and a cancelled action are all refused, and token expiry.
- `backend/tests/test_mcp_bridge.py` (needs the database): the agents' MCP-layer results match
  the direct service tools.
- `python -m backend.pipelines.evaluation.run` scores tool execution accuracy through a real
  in-memory MCP client.

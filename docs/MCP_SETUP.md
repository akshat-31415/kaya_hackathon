# Connecting an MCP client to PiedPiper

PiedPiper serves its procurement specialists as MCP tools over stdio. Any MCP client that can start a local command
(Claude Desktop, Claude Code, Cursor, Amber's own MCP connector) can use it. Replace `<abs>` with the absolute path of
your checkout (for example the folder that holds `kaya/`, `config/` and `.venv/`).

## 1. One-time setup

```
cd <abs>
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m kaya list        # prints every specialist the server will expose as a tool
```

`kaya list` shows the active specialists (number, id, tier, status, name). Each active specialist becomes one MCP
tool with the same id. Add `--all` to also list beta ones; set `KAYA_INCLUDE_BETA=1` in the client's `env` block to
expose them over MCP as well.

## 2. Cloud profile (default)

```json
{
  "mcpServers": {
    "piedpiper": {
      "command": "<abs>/.venv/bin/python",
      "args": ["-m", "kaya", "serve"],
      "cwd": "<abs>"
    }
  }
}
```

Keys come from `<abs>/.env` (copy `.env.example`, never commit it), or you can put them in the client config so no
file is needed:

```json
{
  "mcpServers": {
    "piedpiper": {
      "command": "<abs>/.venv/bin/python",
      "args": ["-m", "kaya", "serve"],
      "cwd": "<abs>",
      "env": {
        "GEMINI_API_KEY": "<your key>",
        "NVIDIA_API_KEY": "<optional backup key>",
        "TAVILY_API_KEY": "<optional, for web research>"
      }
    }
  }
}
```

To use another provider, set `KAYA_CLOUD_PROVIDER` (and that provider's key and `KAYA_MODEL_MAIN`) in the same
`env` block; see `.env.example`. Values in the client's `env` block take precedence over `.env`.

## 3. Private profile (local model, no internet)

```json
{
  "mcpServers": {
    "piedpiper-private": {
      "command": "<abs>/.venv/bin/python",
      "args": ["-m", "kaya", "serve", "--profile", "private"],
      "cwd": "<abs>"
    }
  }
}
```

The private profile talks only to a local Ollama server (`OLLAMA_BASE_URL`, default localhost; model from
`KAYA_MODEL_PRIVATE`). It never contacts a non-local host and never falls back to a cloud provider; web research
steps report `not_run`. Start Ollama and pull the model first (see `docs/PRIVATE_DEPLOYMENT.md`).

## 4. Check it works

- Run `<abs>/.venv/bin/python -m kaya list` and confirm the specialists appear.
- In the client, ask it to list the PiedPiper tools, then call one with a request that matches the tool's input schema.
  Every tool returns the same envelope: status, confidence, result, findings, verbatim evidence with locators,
  handoff (a question for a person when status is `needs_review`) and usage.
- The server writes nothing but protocol messages to stdout; logs go to stderr.
- To see the whole chain without any key, run `python -m kaya demo --replay` and open `demo/out/report.html`.

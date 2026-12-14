# Claude MCP Bridge

An MCP server that lets Claude on claude.ai work on **your own** Linux server: run commands,
read and write files, and hand whole tasks to the Claude Code CLI installed there.

You run one copy on each server you want to reach. Nothing in it points at anyone else's
machine: the address, the secret and the allowed folders all come from your own `.env`.

## Tools

| Tool | What it does |
|---|---|
| `run_command` | Runs a shell command in an allowed folder and returns its output. |
| `claude_execute` | Gives a task to the Claude Code CLI on the server and returns the result. |
| `file_read`, `file_write` | Read or write a file under an allowed folder. |
| `project_status` | Git branch, status and recent commits of a project. |
| `system_info`, `gpu_status` | Load, memory and disks; GPU use where there is one. |

## What you are opening

Read this before you install it. The bridge is a remote shell for whoever holds a valid token.

- **The bridge secret.** A client can register itself, but it gets no token until someone types
  the bridge secret (`BEARER_TOKEN` in `.env`) on the server's own "Approve MCP connection" page.
  That page names the machine being opened. Anyone with the secret can run commands on your
  server: do not share it, and do not type it on a page that names a machine that is not yours.
- **Allowed folders.** Tools only work under the folders in `ALLOWED_DIRS_RAW` (default
  `~/projects`). A shell command can still reach outside them by its own means: the folder list
  limits where a command starts and which files the file tools touch, it is not a jail.
- **Blocked commands.** Commands matching the patterns in `BLOCKED_COMMANDS_RAW` are refused. It
  is a guard against accidents, not a security boundary.
- **Rate limit.** `MAX_REQUESTS_PER_MINUTE` calls per tool (default 10).
- **Audit log.** Every call is logged under `~/.local/share/mcp-bridge`.

## Requirements

- Linux, Python 3.11 or later, and [uv](https://docs.astral.sh/uv/).
- A public HTTPS address for the server. The setup script uses
  [Tailscale Funnel](https://tailscale.com/kb/1223/funnel); any reverse proxy with a real
  certificate works too.
- For `claude_execute`: the Claude Code CLI, installed and signed in on the server.

## Install

On the server:

```bash
git clone https://github.com/tommasobbianchi/Claude-MCP-Bridge.git
cd Claude-MCP-Bridge
./scripts/setup.sh
```

The script:

1. creates `.env` from `.env.example` with a new random bridge secret (an existing `.env` is kept);
2. installs the dependencies with `uv sync`;
3. turns on Tailscale Funnel for port 10000 and writes the resulting address to `PUBLIC_URL`;
4. offers to install a systemd service that runs the bridge as you, from this folder;
5. prints the connector URL.

To run it by hand instead of as a service: `uv run mcp-bridge`.

Check that it answers:

```bash
curl http://127.0.0.1:8787/health
```

## Connect it to claude.ai

1. In claude.ai open Settings, Connectors, and add a custom connector.
2. Name it. Use **Claude MCP Bridge** if you want
   [Ash Nazg Bridge](https://github.com/tommasobbianchi/ashnazg) to find it.
3. URL: your `PUBLIC_URL` followed by `/mcp`, for example
   `https://my-server.example.ts.net:10000/mcp`.
4. claude.ai opens the page **Approve MCP connection**. Check that it names your server, then
   type the bridge secret: the `BEARER_TOKEN` line of your `.env`.

If that page names a machine that is not yours, the connector URL is someone else's. Remove the
connector and add it again with your own address.

## Configuration

Everything lives in `.env`, next to `pyproject.toml`. Restart the bridge after a change.

| Setting | Default | Meaning |
|---|---|---|
| `BEARER_TOKEN` | none, required | The bridge secret typed on the approval page. |
| `PUBLIC_URL` | empty | Public HTTPS address of this server, without `/mcp`. Empty turns OAuth off: only do that on a private network. |
| `SERVER_NAME` | the hostname | Name shown on the approval page. |
| `ALLOWED_DIRS_RAW` | `~/projects` | Comma-separated folders the tools may work in. The first one is where a tool starts when the caller names no folder. |
| `BLOCKED_COMMANDS_RAW` | see `.env.example` | Regex patterns of commands to refuse, separated by `\|`. |
| `MAX_REQUESTS_PER_MINUTE` | `10` | Calls per tool, per minute. |
| `MAX_CONCURRENT_CLAUDE` | `3` | `claude_execute` tasks running at once. |
| `CLAUDE_CLI_PATH` | `claude` | The Claude Code binary. |
| `CLAUDE_DEFAULT_MAX_TURNS`, `CLAUDE_MAX_TIMEOUT` | `5`, `600` | Limits for `claude_execute`. |
| `HOST`, `PORT` | `127.0.0.1`, `8787` | Where the bridge listens. Keep it on localhost behind the HTTPS proxy. |
| `LOG_DIR` | `~/.local/share/mcp-bridge` | Audit log and saved tokens. |
| `STATIC_CLIENT_IDS_RAW` | empty | OAuth client ids typed by hand into a client, comma-separated. |

## Troubleshooting

- **The approval page asks for a secret I do not have.** The secret belongs to whoever runs that
  server. If the page names your machine, it is the `BEARER_TOKEN` in your `.env`. If it names
  another machine, the connector points at the wrong address.
- **"Wrong secret".** Copy the value after `BEARER_TOKEN=` exactly, with no quotes or spaces.
- **"not under any allowed directory".** The folder is outside `ALLOWED_DIRS_RAW`.
- **"Rate limit exceeded".** More than `MAX_REQUESTS_PER_MINUTE` calls to one tool in a minute.
- **claude.ai cannot reach the server.** Open `PUBLIC_URL/health` in a browser. If it does not
  answer, the HTTPS proxy or Funnel is not forwarding to port 8787.
- **Commands cannot see files in `/tmp`.** The systemd service runs with a private `/tmp`.

## Development

```bash
uv sync --extra dev
uv run pytest
```

## License

MIT

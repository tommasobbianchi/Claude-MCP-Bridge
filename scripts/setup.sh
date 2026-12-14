#!/bin/bash
# One-time setup on the server Claude should reach. Safe to run again: it keeps an
# existing .env and never replaces a secret or an address you already set.
set -euo pipefail
cd "$(dirname "$0")/.."
DIR="$PWD"

echo "=== Claude MCP Bridge setup ==="
command -v uv >/dev/null || { echo "uv is required: https://docs.astral.sh/uv/"; exit 1; }

# 1. .env with a fresh bridge secret (hex: no characters that need quoting)
if [ ! -f .env ]; then
    cp .env.example .env
    sed -i "s|^BEARER_TOKEN=.*|BEARER_TOKEN=$(openssl rand -hex 32)|" .env
    chmod 600 .env
    echo "Created .env with a new bridge secret"
else
    echo ".env already exists, keeping it"
fi
mkdir -p "$HOME/projects" "$HOME/.local/share/mcp-bridge"

# 2. Dependencies
echo "Installing dependencies with uv..."
uv sync

# 3. Claude CLI (only claude_execute needs it)
if command -v claude &>/dev/null; then
    echo "Claude CLI: $(claude --version 2>/dev/null || echo available)"
else
    echo "WARNING: claude CLI not found in PATH"
fi

# 4. A public HTTPS address for this server, through Tailscale Funnel
PUBLIC_URL=$(grep '^PUBLIC_URL=' .env | cut -d= -f2-)
if command -v tailscale &>/dev/null && tailscale funnel --https=10000 --bg http://localhost:8787 >/dev/null 2>&1; then
    NAME=$(tailscale status --json | python3 -c 'import sys,json; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')
    case "$PUBLIC_URL" in
        ""|*your-hostname*)
            PUBLIC_URL="https://$NAME:10000"
            sed -i "s|^PUBLIC_URL=.*|PUBLIC_URL=$PUBLIC_URL|" .env
            echo "Public URL: $PUBLIC_URL (written to .env)" ;;
        *)  echo "Funnel is on. Keeping PUBLIC_URL=$PUBLIC_URL from .env" ;;
    esac
else
    echo "WARNING: Tailscale Funnel is not set up. Publish http://localhost:8787 over HTTPS"
    echo "         some other way and put that address in PUBLIC_URL in .env."
fi

# 5. Optionally run it as a service, as you, from this folder
echo ""
read -p "Install the systemd service? [y/N] " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    sed -e "s|__USER__|$USER|g" -e "s|__HOME__|$HOME|g" -e "s|__DIR__|$DIR|g" \
        -e "s|__UV__|$(command -v uv)|g" systemd/mcp-bridge.service \
        | sudo tee /etc/systemd/system/mcp-bridge.service >/dev/null
    sudo systemctl daemon-reload
    sudo systemctl enable mcp-bridge
    sudo systemctl restart mcp-bridge
    echo "Service installed and started"
fi

# 6. What to do next
echo ""
echo "=== SETUP COMPLETE ==="
echo ""
echo "To connect from claude.ai:"
echo "  1. Settings -> Connectors -> Add custom connector"
echo "  2. Name: Claude MCP Bridge"
echo "  3. URL:  ${PUBLIC_URL}/mcp"
echo "  4. claude.ai opens the page \"Approve MCP connection\", which names this"
echo "     machine. Type the bridge secret there: the BEARER_TOKEN line of $DIR/.env"
echo ""
echo "Test locally:"
echo "  curl http://127.0.0.1:8787/health"

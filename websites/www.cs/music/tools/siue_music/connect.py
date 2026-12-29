"""What `make music-mcp-setup` prints: the commands that connect an AI app to the owner's MCP server in this checkout
(siue-music-owner, `siue-music owner-mcp`). Any studio's own AI connects to `siue-music mcp` as the page shows."""
import json
import shlex
from pathlib import Path

DEFAULT_VAULT = "SIUE"
OWNER_SERVER = "siue-music-owner"  # beside the studio's siue-music, which the same app may also run
_DESKTOP_CONFIG = {
    "darwin": "~/Library/Application Support/Claude/claude_desktop_config.json",
    "win32": "%APPDATA%\\Claude\\claude_desktop_config.json",
}


def server_env(base: str, op: str | None, vault: str | None) -> dict[str, str]:
    """The environment the AI app starts the server with: the workroom's address. Vault credentials stay in the
    person's environment (VAULT_TOKEN or the AppRole pair); they are not written into the app config."""
    env = {"SIUE_MUSIC_BASE": base}
    return env


def connect_text(python: Path, tool: Path, base: str, op: str | None, vault: str | None, config: Path, platform: str) -> str:
    env = server_env(base, op, vault)
    claude = ["claude", "mcp", "add", "--scope", "user"]
    for name, value in env.items():
        claude += ["--env", f"{name}={value}"]
    claude += [OWNER_SERVER, "--", str(python), str(tool), "owner-mcp"]
    desktop = {"mcpServers": {OWNER_SERVER: {"command": str(python), "args": [str(tool), "owner-mcp"], "env": env}}}
    desktop_file = _DESKTOP_CONFIG.get(platform, _DESKTOP_CONFIG["darwin"] + " (macOS) or " + _DESKTOP_CONFIG["win32"] + " (Windows)")
    lines = [
        "The owner's MCP server (siue-music-owner) is ready. Connect your AI app with one of these.",
        "",
        "Claude Code (run once, in any folder):",
        "",
        "  " + shlex.join(claude),
        "",
        f"Claude Desktop: add this to {desktop_file} (merge it into \"mcpServers\" if the file has one), then restart the app:",
        "",
        *("  " + line for line in json.dumps(desktop, indent=2).splitlines()),
        "",
        "Any other MCP app: start the same command over stdio with the same environment.",
        "",
        f"The server address is SIUE_MUSIC_BASE above: {base}",
        "To move to another server, change it there, or leave SIUE_MUSIC_BASE out and put",
        f"{{\"base\": \"https://.../music/\"}} in {config}.",
    ]
    lines += ["", "The owner MCP server reads keys from HashiCorp Vault. Set VAULT_TOKEN, or VAULT_ROLE_ID, VAULT_SECRET_ID, CF_ACCESS_CLIENT_ID and CF_ACCESS_CLIENT_SECRET, in the app's environment."]
    lines += ["", "The AI can list and read drafts, publish and delete published drafts, and wait for, pick up and read notes.",
              "Deleting needs the music-publish key's drafts:delete permission, which publish keys have. It cannot delete notes."]
    return "\n".join(lines) + "\n"

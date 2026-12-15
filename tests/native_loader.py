"""Run with a Hermes source checkout on PYTHONPATH. No profile or MCP calls."""

from pathlib import Path
from tempfile import TemporaryDirectory

from hermes_cli.agent_plugins import load_agent_plugin

root = Path(__file__).resolve().parents[1]
with TemporaryDirectory() as data:
    package = load_agent_plugin(root, Path(data))
    assert not package.diagnostics, package.diagnostics
    assert not package.mcp_servers
    (skill,) = package.skills
    assert f"{package.name}:{skill.name}" == "executor:routing"
    assert skill.skill_md == root / "skills/routing/SKILL.md"
    print(f"Loaded {package.name} {package.version} with one skill and no MCP servers.")

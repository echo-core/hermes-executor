import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/routing/SKILL.md"


def test_portable_guidance_only():
    manifest = json.loads((ROOT / "plugin.json").read_text())
    assert (
        manifest["$schema"]
        == "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
    )
    assert manifest["name"] == "executor"
    assert not manifest.get("extensions")
    for file in ("pyproject.toml", "uv.lock", "mcp.json", "plugin.yaml", "__init__.py"):
        assert not (ROOT / file).exists()
    assert [p for p in (ROOT / "skills").rglob("*") if p.is_file()] == [SKILL]


def test_skill_metadata_and_budget():
    prefix, metadata, body = SKILL.read_text().split("---\n", 2)
    assert not prefix
    fields = dict(line.split(": ", 1) for line in metadata.splitlines())
    assert fields["name"] == SKILL.parent.name
    assert 0 < len(fields["description"]) <= 60
    assert len(body.split()) <= 250


def test_deferred_search_envelope():
    example = SKILL.read_text().split("```json\n")[1].split("```")[0]
    assert json.loads(example) == {
        "calls": [
            {"name": "mcp__executor__search", "arguments": {"query": "list folders"}}
        ]
    }

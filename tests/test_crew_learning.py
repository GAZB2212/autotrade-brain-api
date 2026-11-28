import json
import tempfile
import unittest
from pathlib import Path

from src.graph.parser import ObsidianVaultParser
from src.learning.crew import VAULT_AGENTS as AGENTS, apply_lesson, folder


class CrewTests(unittest.TestCase):
    def test_all_roles_and_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for agent in AGENTS:
                for sub in ("Live", "05-Call-Intel/Staged", "00-Identity", "07-Learning"):
                    path = root / folder(agent) / sub / f"{agent}-{sub.split('/')[-1]}.md"
                    path.parent.mkdir(parents=True)
                    path.write_text("crew-example [[ava-Staged]]")
                path = root / folder(agent) / "Live" / f"{agent}-unverified.md"
                path.write_text("---\nstatus: staged\n---\ncrew-example")
            parser = ObsidianVaultParser(root)
            parser.load()
            for agent in AGENTS:
                result = parser.search("crew-example", agent_id=agent)
                self.assertIn(agent + "-Live", [n.name for n in result.primary_nodes])
                self.assertTrue(all(n.name.endswith("-Live") for n in result.primary_nodes + result.connected_nodes))

    def test_scoped_replays(self):
        with tempfile.TemporaryDirectory() as tmp:
            for agent in AGENTS:
                root = Path(tmp) / folder(agent) / "Reviewed-Lessons"
                root.mkdir(parents=True)
                data = dict(agent=agent, trigger="Case type A", near_miss="Case type B",
                            lesson=agent + " approved", evidence="record-1")
                (root / "case.json").write_text(json.dumps(data))
            for agent in AGENTS:
                self.assertIn(agent + " approved", apply_lesson(tmp, agent, "CASE TYPE A"))
                self.assertFalse(apply_lesson(tmp, agent, "Case type B"))
            self.assertFalse(apply_lesson(tmp, "unknown", "Case type A"))

    def test_same_named_manuals_are_preserved_and_scoped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for variant in ("Super Spin", "Super Spin Pro"):
                directory = root / "02-GEG/JAY/01-Machines" / variant
                directory.mkdir(parents=True)
                for title, body in (("Safety", "[[Controls]]"), ("Controls", "Local switches")):
                    (directory / (title + ".md")).write_text(
                        f'---\nmachine: "{variant}"\n---\n# {variant} {title}\n{body}'
                    )
            parser = ObsidianVaultParser(root)
            self.assertEqual(parser.load(), 4)
            self.assertIsNone(parser.get_node("Controls"))
            for variant in ("Super Spin", "Super Spin Pro"):
                result = parser.search(f"{variant} safety", agent_id="jay")
                self.assertTrue(result.primary_nodes)
                self.assertTrue(all(node.path.parent.name == variant
                                    for node in result.primary_nodes + result.connected_nodes))
                safety = parser.get_node(f"02-GEG/JAY/01-Machines/{variant}/Safety")
                self.assertEqual([parser.get_node(link).path.parent.name for link in safety.links],
                                 [variant])
            self.assertFalse(parser.search("safety", agent_id="unregistered").primary_nodes)
            self.assertTrue(parser.search("safety", agent_id="default").primary_nodes)
            self.assertEqual(len(parser.search("safety", max_results=1, agent_id="jay").primary_nodes), 1)

    def test_scoped_links_do_not_expose_another_role(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for role, name, content in (("ava", "Available", "routing [[01-AGENTS-SHARED/FRANK/Private]]"),
                                        ("frank", "Private", "shipping method")):
                path = root / folder(role) / (name + ".md")
                path.parent.mkdir(parents=True)
                path.write_text(content)
            parser = ObsidianVaultParser(root)
            self.assertNotIn("shipping method", parser.search("routing", agent_id="ava").to_prompt_context())
            self.assertFalse(parser.search("shipping method", agent_id="ava").primary_nodes)

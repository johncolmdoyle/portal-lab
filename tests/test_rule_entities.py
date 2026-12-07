"""Each reviewed rule has one stable concept and explicit links to existing tables."""

import unittest
from ops.infra.rule_entities import operations
from portal_lab.rules import RULES, RULE_TABLES, rule_id


class RuleEntityTests(unittest.TestCase):
    def test_rules_have_unique_identities_and_reviewed_relationships(self):
        ops = operations("123456789012", "us-east-1")
        nodes = [op["put"]["properties"] for op in ops if "entity" not in op["put"]]
        edges = [op["put"]["entity"]["edgeId"] for op in ops if "entity" in op["put"]]
        self.assertEqual(len(nodes), len(RULES))
        self.assertEqual(
            len({n["conceptId"]["stringValue"] for n in nodes}), len(RULES)
        )
        for name, definition in RULES.items():
            node = next(
                n
                for n in nodes
                if n["conceptId"]["stringValue"] == "portal_lab_rule_" + name
            )
            self.assertEqual(node["definition"]["stringValue"], definition)
            self.assertEqual(node["nodeType"]["stringValue"], "AWS::CONTEXT::CONCEPT")
            targets = [e["to"] for e in edges if e["from"] == rule_id(name)]
            self.assertEqual(len(targets), 1 + len(RULE_TABLES[name]))
            self.assertTrue(
                all(t.startswith("glueTable:arn%3Aaws%3Aglue%3A") for t in targets)
            )
        self.assertEqual(len(edges), len({(e["from"], e["to"]) for e in edges}))
        self.assertEqual(ops, operations("123456789012", "us-east-1"))

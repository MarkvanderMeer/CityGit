"""Exercise hash-based merges through the CLI against an isolated object store."""

import os
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from click.testing import CliRunner

from cjv import cli
from helper_functions import storing as store


class TestMerge(unittest.TestCase):
    def setUp(self):
        self.runner = CliRunner()
        directory = self.enterContext(TemporaryDirectory())
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(directory)
        self.invoke("init")
        self.repo = Path(".cjv")
        self.objects = self.repo / "objects"

    def invoke(self, *args, exit_code=0):
        result = self.runner.invoke(cli, args)
        self.assertEqual(result.exit_code, exit_code, (result.output, result.exception))
        return result.output

    def commit(self, label, tree, *parents):
        return store.write_object(self.objects, {
            "objects": store.write_object(self.objects, tree),
            "parents": list(parents),
            "author": "Tester",
            "date": "2026-01-01T00:00:00.000000Z",
            "message": label,
        })

    def feature(self, label):
        return store.write_object(self.objects, {"type": "CityJSONFeature", "id": label})

    def branch(self, name):
        return store.branch_path(self.repo, name)

    def tree(self, commit):
        return store.read_tree(self.objects, store.read_commit(self.objects, commit)["objects"])

    def test_fast_forward_by_hash_and_ancestor_noop(self):
        base = self.commit("base", {})
        source = self.commit("source", {"new": self.feature("new")}, base)
        store.write_new_ref(self.branch("main"), base)
        before = set(self.objects.glob("*/*"))

        self.assertIn("Fast-forwarded", self.invoke("merge", source))
        self.assertEqual(store.get_commit_hash(self.branch("main")), source)
        self.assertIn("Already up to date", self.invoke("merge", base))
        self.assertIn("Already up to date", self.invoke("merge", source))
        self.assertEqual(set(self.objects.glob("*/*")), before)

    def test_three_way_keeps_additions_agreement_and_deletions(self):
        old = self.feature("old")
        new = self.feature("new")
        left = self.feature("left")
        right = self.feature("right")
        base = self.commit("base", {"removed": old, "common": self.feature("common")})
        dest = self.commit("dest", {"left": left, "common": new}, base)
        source = self.commit("source", {"removed": old, "right": right, "common": new}, base)
        store.write_new_ref(self.branch("main"), dest)
        store.write_new_ref(self.branch("survey"), source)

        self.invoke("merge", "survey", "--author", "Tester")
        merged = store.get_commit_hash(self.branch("main"))
        self.assertEqual(store.read_commit(self.objects, merged)["parents"], [dest, source])
        self.assertEqual(self.tree(merged), {"left": left, "right": right, "common": new})
        self.assertEqual(store.get_commit_hash(self.branch("survey")), source)

    def test_resolutions_keep_linked_ids_together_and_require_reviewed_tips(self):
        base_hash = self.feature("base")
        dest_hash = self.feature("dest")
        source_hash = self.feature("source")
        source_only = self.feature("uncontested")
        base = self.commit("base", {"building": base_hash, "part": base_hash,
                                    "remove": self.feature("old removal")})
        dest = self.commit("dest", {"building": dest_hash, "part": dest_hash,
                                    "remove": self.feature("edited removal"),
                                    "same-id": self.feature("dest addition")}, base)
        source = self.commit("source", {"building": source_hash, "part": source_hash,
                                        "same-id": self.feature("source addition"),
                                        "uncontested": source_only}, base)
        store.write_new_ref(self.branch("main"), dest)
        store.write_new_ref(self.branch("survey"), source)
        before = set(self.objects.glob("*/*"))

        report = self.invoke("merge", "survey", exit_code=1)
        tips = re.search(r"--expect (\S+)", report)[1]
        self.assertEqual(tips, f"{source}:{dest}")
        self.assertIn("Linked CityObjects", report)
        self.assertIn("source=(missing)", report)
        self.assertIn("same-id: base=(missing)", report)
        self.assertEqual(store.get_commit_hash(self.branch("main")), dest)
        self.assertEqual(set(self.objects.glob("*/*")), before)

        choices = ("--resolve", "part=source", "--resolve", "remove=delete",
                   "--resolve", "same-id=destination")
        self.invoke("merge", "survey", *choices, exit_code=1)
        self.invoke("merge", "survey", "--expect", tips, "--resolve", "part=source",
                    "--resolve", "building=destination", exit_code=1)

        next_source = self.commit("next source", self.tree(source), source)
        self.branch("survey").write_text(f"{next_source}\n", encoding="utf-8")
        self.assertIn("tips differ", self.invoke("merge", "survey", "--expect", tips,
                                               *choices, exit_code=1))
        self.assertEqual(store.get_commit_hash(self.branch("main")), dest)

        self.invoke("merge", "survey", "--expect", f"{next_source}:{dest}",
                    "--author", "Tester", *choices)
        merged = store.get_commit_hash(self.branch("main"))
        self.assertEqual(self.tree(merged), {
            "building": source_hash, "part": source_hash, "uncontested": source_only,
            "same-id": self.tree(dest)["same-id"],
        })

    def test_unrelated_and_multiple_merge_bases(self):
        root = self.commit("root", {})
        other = self.commit("other root", {})
        store.write_new_ref(self.branch("main"), root)
        self.assertIn("no common ancestor", self.invoke("merge", other, exit_code=1))

        left = self.commit("left", {}, root)
        right = self.commit("right", {}, root)
        dest = self.commit("dest", {}, left, right)
        source = self.commit("source", {}, right, left)
        self.branch("main").write_text(f"{dest}\n", encoding="utf-8")
        self.assertIn("Multiple merge bases", self.invoke("merge", source, exit_code=1))
        self.assertEqual(store.get_commit_hash(self.branch("main")), dest)

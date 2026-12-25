"""Cómo se trabaja y qué se copia (`storage.setup`): lo que eligen la entrada y Ajustes. Solo interruptores que
funcionan: cada uno se comprueba contra lo que de verdad decide (`config.resolve`, `hooks.backs_up`)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import storage.hooks as SH  # noqa: E402
from storage import config as SC  # noqa: E402
from storage import external as EX  # noqa: E402
from storage import originals as ORIG  # noqa: E402
from storage import setup as SU  # noqa: E402


class SetupTest(unittest.TestCase):
    def setUp(self):
        self.cfg = SC.default_config()
        self.cfg["accounts"].append({"id": "drive", "provider": "gdrive", "label": "Mi Drive", "root": ""})

    def test_nothing_decided_at_first(self):
        self.assertFalse(SU.decided(self.cfg))
        self.assertEqual(SU.backups(self.cfg), {"finished": False, "projects": False, "originals": False,
                                                "disk": False})

    def test_local_counts_as_decided_and_sends_nothing(self):
        SU.set_mode(self.cfg, "local")
        self.assertTrue(SU.decided(self.cfg))
        self.assertFalse(any(SU.backups(self.cfg).values()))
        self.assertTrue(SU.warnings(self.cfg))                          # todo en un solo sitio
        self.assertIsNotNone(SU.can(self.cfg, "projects"))
        self.assertEqual(SC.problems(self.cfg), [])

    def test_hybrid_turns_on_finished_and_projects_not_originals(self):
        SU.set_mode(self.cfg, "hybrid", "drive")
        self.assertEqual(SU.backups(self.cfg), {"finished": True, "projects": True, "originals": False,
                                                "disk": False})
        self.assertTrue(SH.backs_up(SC.resolve(self.cfg, "vectors")))
        self.assertEqual(SU.warnings(self.cfg), [])
        self.assertEqual(SC.problems(self.cfg), [])

    def test_hybrid_without_account_yet_sends_nothing(self):
        SU.set_mode(self.cfg, "hybrid")
        self.assertTrue(SU.decided(self.cfg))
        self.assertFalse(SU.backups(self.cfg)["projects"])
        SU.set_mode(self.cfg, "hybrid", "drive")                        # al conectar la nube
        self.assertTrue(SU.backups(self.cfg)["projects"])

    def test_each_switch_really_changes_what_happens(self):
        SU.set_mode(self.cfg, "cloud", "drive")
        SU.set_backup(self.cfg, "projects", False)
        self.assertFalse(SH.backs_up(SC.resolve(self.cfg, "designs")))
        self.assertTrue(SU.backups(self.cfg)["finished"])
        SU.set_backup(self.cfg, "finished", False)
        self.assertFalse(SU.backups(self.cfg)["finished"])
        SU.set_backup(self.cfg, "projects", True)
        SU.set_backup(self.cfg, "originals", True)
        self.assertEqual(SU.backups(self.cfg), {"finished": False, "projects": True, "originals": True,
                                                "disk": False})
        self.assertEqual(ORIG.account(self.cfg), "drive")
        SU.set_mode(self.cfg, "local")                                   # en local nada sale
        self.assertFalse(ORIG.enabled(self.cfg))

    def test_changing_mode_keeps_the_hand_made_rules(self):
        SC.add_rule(self.cfg, "global", category="videos", mode="share")
        SU.set_mode(self.cfg, "hybrid", "drive")
        SU.set_mode(self.cfg, "local")
        self.assertEqual(len([r for r in self.cfg["rules"] if r.get("by") != "setup"]), 1)
        self.assertEqual(len([r for r in self.cfg["rules"] if r["id"] == SU.GLOBAL_ID]), 1)

    def test_disk_and_work_folder(self):
        with tempfile.TemporaryDirectory() as d:
            acc = EX.prepare(d, "Disco")
            self.cfg["accounts"].append(acc)
            self.assertFalse(SU.backups(self.cfg)["disk"])
            EX.set_folders(self.cfg, acc["id"], [d])
            self.assertTrue(SU.backups(self.cfg)["disk"])
            SU.set_mode(self.cfg, "local")
            self.assertEqual(SU.warnings(self.cfg), [])
            self.assertEqual(SU.set_work_folder(self.cfg, d), os.path.abspath(d))
            self.assertEqual(SU.work_folder(self.cfg), os.path.abspath(d))
            self.assertGreater(SU.free_space(os.path.join(d, "aun", "no", "existe")), 0)
        self.assertTrue(SU.default_work_folder().endswith("PhootFlow"))


if __name__ == "__main__":
    unittest.main()

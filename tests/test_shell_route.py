import os
import tempfile
import unittest

import shell_route as SR
from workspace_context import project as PC


class ShellRouteTest(unittest.TestCase):
    def test_route_from_context_by_first_use(self):
        d = tempfile.mkdtemp()
        PC.note_use(d, "events:boda", now="2026-12-01T10:00:00")
        PC.note_use(d, "env:studio", now="2026-12-01T11:00:00")
        PC.note_use(d, "ws:dtf", now="2026-12-01T12:00:00")
        PC.note_use(d, "env:events", now="2026-12-02T09:00:00")   # volver a Events no la mueve
        PC.note_use(d, "env:studio", now="2026-12-02T10:00:00")
        self.assertEqual(SR.route(d), ["events", "studio", "ws:dtf"])
        self.assertEqual(SR.route(os.path.join(d, "no_existe")), [])
        self.assertEqual(SR.route(""), [])

    def test_key_of(self):
        self.assertEqual([SR.key_of(t) for t in ("env:vector", "events:disco", "ws:tattoo", "raro", "x:y", None)],
                         ["vector", "events", "ws:tattoo", "", "", ""])

    def test_next_steps(self):
        self.assertEqual(SR.next_steps("events"), ["studio", "edits", "flow"])
        self.assertEqual(SR.next_steps("events", done=["studio"]), ["edits", "flow", "library"])
        self.assertEqual(SR.next_steps("fashion", allowed=lambda k: not k.startswith("ws:")), ["render", "graphics", "flow"])
        self.assertEqual(SR.next_steps("ws:tattoo"), ["flow", "library"])
        self.assertEqual(SR.next_steps("desconocido"), [])
        for k, steps in SR.NEXT.items():
            self.assertNotIn(k, steps)


if __name__ == "__main__":
    unittest.main()

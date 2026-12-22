"""Registro de la IA (`ai_system.store`, `ia.db`): llamadas, aprobaciones y auditoría encadenada de solo añadir, con
ids y hechos y nunca el contenido."""
import os
import sqlite3
import tempfile
import time
import unittest

import approval as AP
from actions import registry as REG
from actions.registry import Action
from ai_system import store as S
from ai_system import tools as T


class Hist:
    v = 0

    def token(self):
        return self.v

    def rollback(self, t):
        self.v = t
        return True

    def describe(self):
        return "doc"


class Store(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.st = S.AiStore(self.cfg)
        self.h = Hist()

        def ex(aid, p):
            self.h.v += 1
            return True
        self.eng = T.ToolEngine(execute=ex, history=lambda env: self.h, audit=self.st.sink)
        REG.register(Action("graphics.zz.doc", "graphics", "Doc", effect="document", undo="history", ai=True))
        REG.register(Action("graphics.zz.mark", "graphics", "Marca", effect="document", ai=True,
                            params={"texto": {"type": "str", "max_len": 200}}))

    def tearDown(self):
        self.st.close()
        for k in [k for k in REG._REGISTRY if ".zz." in k]:
            REG._REGISTRY.pop(k)

    def test_where(self):
        self.assertEqual(self.st.path, os.path.join(self.cfg, "ia", "ia.db"))

    def test_calls_approvals_audit(self):
        t = self.eng.task("autonomous")
        self.eng.call(t, "graphics.zz.doc")
        self.eng.call(t, "graphics.zz.mark", {"texto": "Boda de Ana y Luis en la finca"})
        REG._REGISTRY["graphics.zz.mark2"] = Action("graphics.zz.mark2", "graphics", "M", effect="document", ai=True)
        r = self.eng.call(t, "graphics.zz.mark2")
        self.eng.answer(AP.response(AP.from_dict(r.approval), "approve"))
        self.eng.call(t, "graphics.zz.mark2", approval_id=r.approval_id)
        calls = self.st.calls(t.id)
        self.assertEqual([c["code"] for c in calls], [T.DONE, T.NEEDS_APPROVAL, T.NEEDS_APPROVAL, T.DONE])
        self.assertEqual(calls[1]["params"], ["texto"])
        ap = self.st.approvals(t.id)
        self.assertEqual([(a["answer"], a["by"], a["via"]) for a in ap],
                         [(None, None, None), ("approve", "user", "click")])   # la del texto quedó sin contestar
        self.assertGreater(ap[1]["expires"], time.time())
        events = [e["event"] for e in self.st.audit()]
        self.assertEqual(events[0], "task")
        self.assertIn("approval_answer", events)
        # nada del contenido: ni el texto del parámetro ni nada que no sean ids y hechos
        with open(self.st.path, "rb") as f:
            raw = f.read()
        for p in (self.st.path + "-wal",):
            if os.path.exists(p):
                with open(p, "rb") as f:
                    raw += f.read()
        self.assertNotIn("finca".encode(), raw)
        self.assertNotIn("Ana".encode(), raw)

    def test_only_allowed_keys(self):
        self.st.sink("tool", {"task": "t1", "tool": "x", "path": "C:/Clientes/Ana/boda.jpg", "params": ["a"],
                              "doc": {"titulo": "secreto"}, "code": "done"})
        data = self.st.audit("t1")[0]["data"]
        self.assertEqual(set(data), {"task", "tool", "params", "code"})

    def test_chain_append_only(self):
        t = self.eng.task("autonomous")
        for _ in range(3):
            self.eng.call(t, "graphics.zz.doc")
        self.assertEqual(self.st.verify(), (True, None))
        db = sqlite3.connect(self.st.path)
        with self.assertRaises(sqlite3.DatabaseError):
            db.execute("UPDATE ai_audit SET event='x' WHERE id=2")
        with self.assertRaises(sqlite3.DatabaseError):
            db.execute("DELETE FROM ai_audit WHERE id=2")          # reciente: no se borra
        # alguien quita los disparadores y la toca a mano: la cadena lo dice
        db.execute("DROP TRIGGER ai_audit_no_update")
        db.execute("UPDATE ai_audit SET data='{}' WHERE id=2")
        db.commit()
        db.close()
        self.assertEqual(self.st.verify(), (False, 2))

    def test_prune_by_date(self):
        now = [time.time() - 40 * 86400]
        st = S.AiStore(tempfile.mkdtemp(), clock=lambda: now[0])
        st.sink("tool", {"task": "old", "tool": "x", "code": "done"})
        now[0] = time.time()
        st.sink("tool", {"task": "new", "tool": "x", "code": "done"})
        self.assertEqual(st.prune(days=1), 1)                     # nunca menos de RETENTION_DAYS
        self.assertEqual([e["task"] for e in st.audit()], ["new"])
        self.assertEqual([c["task"] for c in st.calls()], ["new"])
        self.assertTrue(st.verify()[0])
        st.close()


if __name__ == "__main__":
    unittest.main()

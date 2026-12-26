"""The autotuning in the app (docs/ROADMAP.md fase 42): which numbers of a sketch may change, the
search on the situations of the Palestra, the new sketch with the best values. app/icaro_app.py
mixes TuneMixin into its App and adds ROUTES to its own. The work is in scripts/tune.py.

TuneMixin uses these App members: root, fields, robots_folder, jobs, build(), require_webots(),
check_sketch(). Python 3 standard library only."""

import os
import sys

APP_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(APP_DIR), "scripts"))

import robots  # noqa: E402
import scenarios  # noqa: E402
import tune  # noqa: E402
from sketches import UserError  # noqa: E402


def _suggested(row):
    """Limits to start from for a number that has none: half to one and a half times its value."""
    if row["min"] is not None:
        return row["min"], row["max"]
    v = row["valore"]
    lo, hi = sorted((0.5 * v, 1.5 * v)) if v else (0, 1)
    if row["intero"]:
        return (int(lo // 1), int(-(-hi // 1))) if v else (0, 1)
    return float("%.3g" % lo), float("%.3g" % hi)


class TuneMixin:
    def tune_info(self, query, body):
        """The numbers of a sketch that can be tuned (with limits to start from), the last
        searches and the size of a search."""
        name = self.check_sketch((query.get("sketch") or [""])[0])
        rows = []
        for r in tune.constants(name, self.root):
            if "valore" in r and not r.get("doppio"):
                lo, hi = _suggested(r)
                r = dict(r, da=lo, a=hi)
            rows.append(r)
        return {"sketch": name, "costanti": rows, "ricerche": tune.list_all(self.root), "limiti": tune.LIMITS,
                "massimo": tune.MAX_PARAMS, "nome": tune.free_name(name, self.root)}

    def tune_start(self, query, body):
        """Starts a search ("sketch", "parametri": {name: [min, max]}, "situazioni": [names],
        "candidati", "prove", "finale", "insieme", "seme", "blu", "robot") or goes on with one ("riprendi": id)."""
        parallel = body.get("insieme", 2)
        lo, hi = tune.LIMITS["insieme"]
        if isinstance(parallel, bool) or not isinstance(parallel, int) or not lo <= parallel <= hi:
            raise UserError("insieme: serve un intero da %d a %d" % (lo, hi))
        if body.get("riprendi"):
            state = tune.load(body["riprendi"], self.root)
            if state["stato"] == "finita":
                raise UserError("questa ricerca è già finita")
            self.check_sketch(state["sketch"])
        else:
            name, ranges, names = self.check_sketch(body.get("sketch")), body.get("parametri"), body.get("situazioni")
            if not isinstance(ranges, dict) or not isinstance(names, list) or not all(isinstance(n, str) for n in names):
                raise UserError("servono parametri ({nome: [minimo, massimo]}) e situazioni (una lista)")
            state = tune.new_state(name, tune.choose(name, ranges, self.root), {n: scenarios.load(n, self.root) for n in names},
                                   body.get("candidati", tune.CANDIDATES), body.get("prove", tune.TRIES),
                                   body.get("finale", tune.FINAL_TRIES), body.get("seme", 1),
                                   self.check_sketch(body.get("blu") or scenarios.BLUE), body.get("robot") or robots.STANDARD, self.root)
        config = robots.load_config(state["robot"], self.fields, self.robots_folder)
        webots = self.require_webots()

        def work(job):
            self.build(job, [self.check_sketch(state["blu"])])
            shown = [None]

            def change(s):
                job.tune = tune.view(s)
                if (s["fase"], job.tune["fatte"]) != shown[0]:
                    shown[0] = (s["fase"], job.tune["fatte"])
                    job.log("== %s: %d prove su %d" % (s["fase"] or "regolazione", job.tune["fatte"], job.tune["chieste"]))

            tune.run(state, lambda copy: self.build(job, [copy]), self.root, parallel, webots, config,
                     on_start=job.attach, stopped=lambda: job.stopping, on_change=change)
            job.tune = tune.view(state)
            if job.tune["testo"]:
                job.log(job.tune["testo"])
            return job.tune

        return self.jobs.start("tune", "Regolo %s" % state["sketch"], work)

    def tune_write(self, query, body):
        """The best values of a search ("id") as a new sketch ("nome")."""
        path = tune.write_sketch(tune.load(body.get("id"), self.root), body.get("nome"), self.root)
        return {"sketch": body["nome"], "path": path}


ROUTES = {
    ("GET", "/api/regola"): "tune_info",
    ("POST", "/api/regola/avvia"): "tune_start",
    ("POST", "/api/regola/crea"): "tune_write",
}

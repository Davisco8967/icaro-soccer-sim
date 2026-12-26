"""The Palestra in the app (docs/ROADMAP.md fase 40): situations drawn on the field, many tries of
one with a sketch, the comparison with another version. app/icaro_app.py mixes DrillMixin into its
App and adds ROUTES to its own. The work is in scripts/scenarios.py and controllers/referee/drill.py.

DrillMixin uses these App members: root, fields, robots_folder, jobs, build(), require_webots(),
check_sketch(). Python 3 standard library only."""

import concurrent.futures
import json
import os
import sys
import threading

APP_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(APP_DIR), "scripts"))

import robots  # noqa: E402
import scenarios  # noqa: E402  (puts controllers/referee on the path)
import drill  # noqa: E402
from sketches import UserError  # noqa: E402

REFEREE = "referee: "  # what the referee prints: the line of its log


def try_line(line):
    """The try that ended, if `line` of the Webots output says so, else None."""
    if not line.startswith(REFEREE) or '"try_end"' not in line:
        return None
    try:
        e = json.loads(line[len(REFEREE):])
        return {k: e[k] for k in ("try", "ok", "why", "time")}
    except (ValueError, KeyError, TypeError):
        return None


class DrillMixin:
    def drills_list(self, query, body):
        """The situations of situazioni/ (with the error of a wrong file) and what the editor
        needs: objectives, reasons, limits."""
        return {"situazioni": scenarios.list_all(self.root), "obiettivi": drill.GOALS, "perche": drill.WHY,
                "variazione": {k: v[0] for k, v in drill.VARIATION.items()}, "tempo": drill.TIME,
                "prove_max": drill.MAX_TRIES}

    def drills_save(self, query, body):
        return {"situazione": scenarios.save(body.get("nome"), body.get("situazione"), self.root,
                                             replace=bool(body.get("replace")))}

    def drills_delete(self, query, body):
        scenarios.delete(body.get("nome"), self.root)
        return {"deleted": body.get("nome")}

    def drills_check(self, query, body):
        """The situation being drawn: {ok, errore?}; never a 400, the editor shows the reason."""
        try:
            scenarios.check(body.get("situazione"))
        except UserError as e:
            return {"ok": False, "errore": str(e)}
        return {"ok": True}

    def drills_run(self, query, body):
        """Tries of a situation ("situazione", with its "nome" if saved) by "sketch", and the same
        tries by "contro" (another version) if given; "blu" and "robot"; "prove", "seme". "tutte": every saved situation, one after the
        other (did the new version break something?). Result: {"giri": [one per situation]}."""
        if body.get("tutte"):
            plan = [(s.pop("nome"), s) for s in scenarios.list_all(self.root) if "errore" not in s]
            if not plan:
                raise UserError("non c'è nessuna situazione salvata")
        else:
            plan = [(body.get("nome") or "nuova", scenarios.check(body.get("situazione")))]
            scenarios.path_of(plan[0][0], self.root)  # a good name
        versions = [self.check_sketch(body.get("sketch"))]
        if body.get("contro"):
            versions.append(self.check_sketch(body["contro"]))
        blue = self.check_sketch(body.get("blu") or scenarios.BLUE)
        robot = body.get("robot") or robots.STANDARD
        config = robots.load_config(robot, self.fields, self.robots_folder)
        tries, seed = body.get("prove", scenarios.TRIES), body.get("seme", 1)
        for value, top, what in ((tries, drill.MAX_TRIES, "prove"), (seed, 10 ** 6, "seme")):
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= top:
                raise UserError("%s: serve un intero da 1 a %d" % (what, top))
        webots = self.require_webots()

        def work(job):
            self.build(job, sorted(set(versions + [blue])))
            job.drill = {"giri": []}
            for name, situation in plan:
                if job.stopping:
                    break
                one(job, name, situation)
            if not job.stopping and any(v["risultato"]["n"] < tries for g in job.drill["giri"] for v in g["versioni"]):
                raise UserError("le prove non sono arrivate in fondo: guarda la console")
            return job.drill

        def one(job, name, situation):
            state = {"nome": name, "obiettivo": situation["obiettivo"], "chieste": tries,
                     "versioni": [{"sketch": v, "prove": [], "risultato": None} for v in versions]}
            job.drill["giri"].append(state)
            lock = threading.Lock()
            job.log("== palestra: %s, %d prove di %s" % (name, tries, " e ".join(versions)))

            def play(row):
                def on_line(line):
                    done = try_line(line)
                    if done is None:
                        return
                    with lock:
                        row["prove"] = row["prove"] + [done]
                    job.log("%s · prova %d di %d: %s (%s, %s s)" % (
                        row["sketch"], done["try"], tries, "riuscita" if done["ok"] else "fallita",
                        drill.WHY.get(done["why"], done["why"]), ("%.1f" % done["time"]).replace(".", ",")))
                info = scenarios.run(name, row["sketch"], blue, tries, seed, situation, self.root, fast=True, webots=webots,
                                     robots={"yellow": config}, robot_names={"yellow": robot}, on_start=job.attach, on_line=on_line)
                row.update(risultato=info["drill"], id=info["id"], problemi=info["problems"],
                           testo=scenarios.text(name, row["sketch"], info["drill"]))
                job.log(row["testo"])

            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                for future in [pool.submit(play, row) for row in state["versioni"]]:
                    future.result()
            if len(versions) == 2:
                a, b = (row["risultato"] for row in state["versioni"])
                if a["n"] and b["n"]:
                    state["confronto"] = scenarios.comparison(a, b)
                    names = versions if versions[0] != versions[1] else ["A", "B"]
                    state["confronto"]["testo"] = scenarios.comparison_text(state["confronto"], *names)
                    job.log(state["confronto"]["testo"])

        return self.jobs.start("drill", "Palestra: " + ("tutte le situazioni" if len(plan) > 1 else plan[0][0]), work)


ROUTES = {
    ("GET", "/api/situazioni"): "drills_list",
    ("POST", "/api/situazioni/salva"): "drills_save",
    ("POST", "/api/situazioni/elimina"): "drills_delete",
    ("POST", "/api/situazioni/controlla"): "drills_check",
    ("POST", "/api/situazioni/prova"): "drills_run",
}

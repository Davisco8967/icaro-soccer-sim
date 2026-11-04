#!/usr/bin/env python3
"""Compares a simulated and a real run of the calibration trials (docs/TARATURA.md).

  python3 scripts/compare_runs.py logs/prova_sim.csv prova_vera.csv
  python3 scripts/compare_runs.py sim.csv vero.csv --columns enc0,heading,ir_max --aligned logs/confronto.csv

Both files are the CSV printed by sketches/prova_taratura: either clean (header "t_ms,trial,
...") or a raw serial capture (lines "CSV,..." among other prints). For each trial and each
column common to both, the real run is interpolated at the times of the simulated one
(time from the start of the trial); encoders are compared from their value at the start of
the trial and the heading as an angle. Prints RMSE, largest error and RMSE relative to the
range of the real values; above --tolerance (default 0.15) the column is marked "da tarare".
--aligned writes the two runs side by side, for a chart in a spreadsheet.
Python 3 standard library only.
"""

import argparse
import math
import sys

KEYS = ("t_ms", "trial")


def load(path):
    """(header, rows) of a trial CSV; rows are lists of floats."""
    header, rows = None, []
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.strip()
            if line.startswith("CSV,"):
                line = line[4:]
            elif header is None and not line.startswith("t_ms"):
                continue  # other prints of a raw serial capture
            if not line or line == "CSV_END":
                continue
            cells = line.split(",")
            if header is None:
                header = cells
                continue
            try:
                values = [float(c) for c in cells]
            except ValueError:
                continue
            if len(values) == len(header):
                rows.append(values)
    if header is None or "t_ms" not in header or "trial" not in header:
        raise ValueError("%s: no trial CSV header (t_ms,trial,...)" % path)
    return header, rows


def by_trial(header, rows):
    """{trial: (times in s from the trial start, {column: values})}, encoders from their start value."""
    t_i, k_i = header.index("t_ms"), header.index("trial")
    out = {}
    for row in rows:
        out.setdefault(int(row[k_i]), []).append(row)
    trials = {}
    for trial, group in out.items():
        t0 = group[0][t_i]
        cols = {}
        for j, name in enumerate(header):
            if name in KEYS:
                continue
            values = [r[j] for r in group]
            if name.startswith("enc"):
                values = [v - values[0] for v in values]
            cols[name] = values
        trials[trial] = ([(r[t_i] - t0) / 1000.0 for r in group], cols)
    return trials


def interpolate(times, values, t):
    """Linear interpolation of (times, values) at t; None outside."""
    if not times or t < times[0] or t > times[-1]:
        return None
    lo, hi = 0, len(times) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if times[mid] <= t:
            lo = mid
        else:
            hi = mid
    if times[hi] == times[lo]:
        return values[lo]
    a = (t - times[lo]) / (times[hi] - times[lo])
    return values[lo] + a * (values[hi] - values[lo])


def difference(name, sim, real):
    if name == "heading":  # angle: shortest way round
        return (sim - real + 180.0) % 360.0 - 180.0
    return sim - real


def compare(sim, real, columns=None):
    """[(trial, column, rmse, max_error, nrmse, n)] for every trial and column in both runs."""
    results = []
    for trial in sorted(set(sim) & set(real)):
        st, scols = sim[trial]
        rt, rcols = real[trial]
        names = [c for c in scols if c in rcols and (columns is None or c in columns)]
        for name in names:
            errors, seen = [], []
            for t, v in zip(st, scols[name]):
                r = interpolate(rt, rcols[name], t)
                if r is not None:
                    errors.append(difference(name, v, r))
                    seen.append(r)
            if not errors:
                continue
            rmse = math.sqrt(sum(e * e for e in errors) / len(errors))
            span = max(seen) - min(seen)
            nrmse = rmse / span if span > 1e-9 else (0.0 if rmse < 1e-9 else float("inf"))
            results.append((trial, name, rmse, max(abs(e) for e in errors), nrmse, len(errors)))
    return results


def aligned(sim, real, columns=None):
    """{trial: (sim times, {column: (sim values, real values at the sim times or None)})} for
    every trial and column in both runs: the two runs side by side."""
    out = {}
    for trial in sorted(set(sim) & set(real)):
        st, scols = sim[trial]
        rt, rcols = real[trial]
        cols = [c for c in scols if c in rcols and (columns is None or c in columns)]
        out[trial] = (st, {c: (scols[c], [interpolate(rt, rcols[c], t) for t in st]) for c in cols})
    return out


def write_aligned(path, sim, real, columns):
    with open(path, "w", encoding="utf-8") as f:
        names = None
        for trial, (st, cols) in aligned(sim, real, columns).items():
            if names is None:
                names = list(cols)
                f.write("trial,t_s," + ",".join("%s_sim,%s_real" % (c, c) for c in names) + "\n")
            for i, t in enumerate(st):
                cells = [str(trial), "%.3f" % t]
                for c in names:
                    r = cols[c][1][i]
                    cells += ["%g" % cols[c][0][i], "" if r is None else "%g" % r]
                f.write(",".join(cells) + "\n")


def main(argv=None):
    p = argparse.ArgumentParser(description="Compare simulated and real calibration trials.")
    p.add_argument("sim")
    p.add_argument("real")
    p.add_argument("--columns", default=None, help="comma separated, default: all in both files")
    p.add_argument("--tolerance", type=float, default=0.15, help="largest RMSE / range still fine")
    p.add_argument("--aligned", default=None, help="CSV with both runs side by side")
    args = p.parse_args(argv)
    columns = set(args.columns.split(",")) if args.columns else None
    sh, srows = load(args.sim)
    rh, rrows = load(args.real)
    sim, real = by_trial(sh, srows), by_trial(rh, rrows)
    results = compare(sim, real, columns)
    if not results:
        sys.exit("nothing to compare: no common trial or column")
    print("%-5s %-10s %10s %10s %8s  %s" % ("trial", "column", "rmse", "max", "rmse/rng", "verdict"))
    bad = 0
    for trial, name, rmse, worst, nrmse, _ in results:
        ok = nrmse <= args.tolerance
        bad += not ok
        print("%-5d %-10s %10.3f %10.3f %8.2f  %s" % (trial, name, rmse, worst, nrmse, "ok" if ok else "da tarare"))
    if args.aligned:
        write_aligned(args.aligned, sim, real, columns)
        print("aligned runs -> %s" % args.aligned)
    print("%d of %d comparisons within tolerance" % (len(results) - bad, len(results)))
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

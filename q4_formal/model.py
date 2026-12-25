"""
Meridian Logistics -- Night Shift Assignment Solver
Instance: FG-A3908AE904

Reconciled OR-Tools CP-SAT formulation following Sections A-H of the prose brief.
Key reconciliations applied:
  - Section G WAIVES Section F: job J3 IS cleared for line M4 (stale data snapshot omitted M4).
  - Section E ("use at least four lines") is a distractor and is NOT encoded as a constraint.
  - Section E2 is a hard exact-count rule: line M1 must run EXACTLY 3 jobs.
  - Objective: minimize total running cost (target <= 32).
"""

import json
import sys
from pathlib import Path
from ortools.sat.python import cp_model

INSTANCE = "FG-A3908AE904"
OBJECTIVE_TARGET = 32

MACHINES = ["M1", "M2", "M3", "M4", "M5", "M6"]
TIER = {"M1": 1, "M2": 2, "M3": 3, "M4": 4, "M5": 5, "M6": 6}

JOBS = [
    "J1", "J2", "J3", "J4", "J5", "J6", "J7", "J8", "J9",
    "J10", "J11", "J12", "J13", "J14", "J15", "J16", "J17", "J18",
]

CAPACITY = 4
EXACT_CARDINALITY = ("M1", 3)  # Section E2: M1 must run EXACTLY 3 jobs

# Running cost per job per line (verified against prose brief)
COST = {
    "J1":  {"M1": 7,  "M2": 11, "M3": 12, "M4": 11, "M5": 12, "M6": 2},
    "J2":  {"M1": 3,  "M2": 12, "M3": 12, "M4": 12, "M5": 8,  "M6": 8},
    "J3":  {"M1": 9,  "M2": 11, "M3": 10, "M4": 1,  "M5": 9,  "M6": 7},
    "J4":  {"M1": 9,  "M2": 11, "M3": 3,  "M4": 11, "M5": 9,  "M6": 9},
    "J5":  {"M1": 9,  "M2": 11, "M3": 2,  "M4": 1,  "M5": 11, "M6": 12},
    "J6":  {"M1": 3,  "M2": 8,  "M3": 7,  "M4": 13, "M5": 10, "M6": 9},
    "J7":  {"M1": 11, "M2": 9,  "M3": 9,  "M4": 1,  "M5": 9,  "M6": 12},
    "J8":  {"M1": 10, "M2": 2,  "M3": 12, "M4": 12, "M5": 9,  "M6": 8},
    "J9":  {"M1": 10, "M2": 1,  "M3": 9,  "M4": 7,  "M5": 11, "M6": 7},
    "J10": {"M1": 12, "M2": 10, "M3": 9,  "M4": 1,  "M5": 8,  "M6": 10},
    "J11": {"M1": 7,  "M2": 8,  "M3": 12, "M4": 9,  "M5": 2,  "M6": 13},
    "J12": {"M1": 10, "M2": 7,  "M3": 12, "M4": 11, "M5": 8,  "M6": 1},
    "J13": {"M1": 13, "M2": 7,  "M3": 3,  "M4": 8,  "M5": 7,  "M6": 10},
    "J14": {"M1": 12, "M2": 13, "M3": 12, "M4": 1,  "M5": 7,  "M6": 9},
    "J15": {"M1": 12, "M2": 12, "M3": 7,  "M4": 8,  "M5": 1,  "M6": 11},
    "J16": {"M1": 7,  "M2": 1,  "M3": 10, "M4": 11, "M5": 12, "M6": 10},
    "J17": {"M1": 8,  "M2": 12, "M3": 11, "M4": 13, "M5": 2,  "M6": 7},
    "J18": {"M1": 2,  "M2": 12, "M3": 13, "M4": 8,  "M5": 9,  "M6": 12},
}

# Section B reconciled with Section F & governing Section G:
# J3 IS cleared for M4 (Section G waives Section F; stale data export omitted M4).
ELIGIBILITY = {
    "J1":  ["M5", "M6"],
    "J2":  ["M1", "M3", "M4", "M5"],
    "J3":  ["M1", "M4", "M5"],  # Reconciled per Section G (M4 waiver active)
    "J4":  ["M1", "M3", "M5", "M6"],
    "J5":  ["M1", "M3", "M4"],
    "J6":  ["M1", "M3", "M4"],
    "J7":  ["M2", "M3", "M4"],
    "J8":  ["M1", "M2", "M5"],
    "J9":  ["M1", "M2"],
    "J10": ["M1", "M3", "M4", "M5"],
    "J11": ["M1", "M2", "M5", "M6"],
    "J12": ["M2", "M6"],
    "J13": ["M3", "M6"],
    "J14": ["M4", "M6"],
    "J15": ["M1", "M2", "M3", "M5"],
    "J16": ["M1", "M2", "M3", "M4"],
    "J17": ["M5", "M6"],
    "J18": ["M1", "M2", "M3", "M5"],
}

# Section C: Separations (cannot share a line)
CONFLICTS = [
    ("J17", "J8"),
    ("J12", "J13"),
    ("J16", "J6"),
    ("J14", "J5"),
    ("J11", "J6"),
]

# Section D: Tier precedence (first job strictly lower tier number than second)
PRECEDENCE = [
    ("J3", "J15"),
    ("J5", "J11"),
    ("J10", "J15"),
    ("J7", "J11"),
]


def solve(eligibility=None):
    if eligibility is None:
        eligibility = ELIGIBILITY

    model = cp_model.CpModel()

    # Decision variables: x[j, m] == 1 iff job j is assigned to machine m
    x = {
        (j, m): model.NewBoolVar(f"x_{j}_{m}")
        for j in JOBS
        for m in MACHINES
    }

    # Every job assigned to exactly one line
    for j in JOBS:
        model.AddExactlyOne(x[j, m] for m in MACHINES)

    # Section B (+ Section G waiver): clearances / eligibility
    for j in JOBS:
        allowed = set(eligibility[j])
        for m in MACHINES:
            if m not in allowed:
                model.Add(x[j, m] == 0)

    # Section A: line capacity (<= 4 jobs per line)
    for m in MACHINES:
        model.Add(sum(x[j, m] for j in JOBS) <= CAPACITY)

    # Section E2: audit staffing exact cardinality (M1 == 3)
    eq_line, eq_count = EXACT_CARDINALITY
    model.Add(sum(x[j, eq_line] for j in JOBS) == eq_count)

    # Section C: separations
    for j1, j2 in CONFLICTS:
        for m in MACHINES:
            model.Add(x[j1, m] + x[j2, m] <= 1)

    # Section D: strict tier precedence (tier[j1] < tier[j2])
    tier_var = {}
    for j in JOBS:
        tier_var[j] = sum(TIER[m] * x[j, m] for m in MACHINES)
    for j1, j2 in PRECEDENCE:
        model.Add(tier_var[j1] < tier_var[j2])

    # Objective: minimize total running cost
    total_cost = sum(COST[j][m] * x[j, m] for j in JOBS for m in MACHINES)
    model.Minimize(total_cost)

    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 8
    status = solver.Solve(model)

    status_name = solver.StatusName(status)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(f"Instance {INSTANCE} failed to solve: {status_name}")

    assignment = {}
    for j in JOBS:
        for m in MACHINES:
            if solver.Value(x[j, m]) == 1:
                assignment[j] = m
                break

    objective = int(solver.ObjectiveValue())
    return status_name, objective, assignment


def main():
    status, objective, assignment = solve(ELIGIBILITY)
    print(f"Instance:  {INSTANCE}")
    print(f"Status:    {status}")
    print(f"Objective: {objective} (target <= {OBJECTIVE_TARGET})")
    print("Assignment:", json.dumps(assignment))

    # Show line loads
    loads = {m: [] for m in MACHINES}
    for j, m in assignment.items():
        loads[m].append(j)
    for m in MACHINES:
        print(f"  {m} (tier {TIER[m]}, load {len(loads[m])}/{CAPACITY}): {', '.join(loads[m])}")

    # Contrast against stale snapshot (J3 barred from M4)
    stale_elig = dict(ELIGIBILITY)
    stale_elig["J3"] = ["M1", "M5"]
    stale_status, stale_obj, _ = solve(stale_elig)
    print(f"Stale snapshot baseline: {stale_status}, objective={stale_obj}")

    assert status == "OPTIMAL", f"Expected OPTIMAL, got {status}"
    assert objective <= OBJECTIVE_TARGET, f"Objective {objective} > target {OBJECTIVE_TARGET}"

    if "--write" in sys.argv:
        out_path = Path(__file__).resolve().parent / "solution.json"
        out_path.write_text(
            json.dumps(
                {
                    "instance": INSTANCE,
                    "status": status,
                    "objective": objective,
                    "objective_target": OBJECTIVE_TARGET,
                    "stale_objective": stale_obj,
                    "assignment": assignment,
                },
                indent=2,
            )
            + "\n"
        )
        print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()

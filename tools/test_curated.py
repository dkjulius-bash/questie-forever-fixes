"""Headless tests for the curated layers (added quests, class restrictions, gap-fill helpers)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import curated  # noqa: E402
import zone_audit  # noqa: E402

results = []


def check(name, cond, detail=""):
    results.append(bool(cond))
    print(f"{'PASS' if cond else 'FAIL'}: {name}" + (f" -- {detail}" if detail and not cond else ""))


FTYPES = {
    "Quest": {"name": "string", "startedBy": "table", "finishedBy": "table", "objectives": "table",
              "objectivesText": "table", "preQuestSingle": "table", "reputationReward": "table",
              "questLevel": "number", "requiredLevel": "number", "requiredRaces": "number",
              "requiredClasses": "number", "sourceItemId": "number", "zoneOrSort": "number",
              "nextQuestInChain": "number", "specialFlags": "number", "triggerEnd": "table"},
    "Npc": {"name": "string", "questStarts": "table", "questEnds": "table", "spawns": "table", "zoneID": "number"},
    "Object": {"name": "string", "questStarts": "table", "questEnds": "table", "spawns": "table", "zoneID": "number"},
    "Item": {"name": "string", "startQuest": "number", "npcDrops": "table", "objectDrops": "table"},
}


class FakeDB:
    ftypes = FTYPES

    def __init__(self, **rows):
        self.rows = {k: dict(rows.get(k, {})) for k in FTYPES}

    def get(self, kind, eid):
        return self.rows[kind].get(eid)

    def ids(self, kind):
        return set(self.rows[kind])


def fresh():
    patch = {k: {} for k in FTYPES}
    sources = {k: {} for k in FTYPES}
    return patch, sources, []


def quest_entry(**row_over):
    row = {"name": "Q", "questLevel": 60, "requiredLevel": 58, "startedBy": {"1": [100]}, "finishedBy": {"1": [100]},
           "objectives": {"3": [[16686], [16688]]}, "zoneOrSort": 1537}
    row.update(row_over)
    return {"name": row["name"], "faction": "Alliance", "row": row, "overrides": {}}


# 1
db = FakeDB(Npc={100: {"name": "Giver"}})
patch, sources, reasons = fresh()
log = curated.apply_added_quests(patch, sources, reasons, db, {"quests": {"500": quest_entry()}})
q = patch["Quest"].get(500, {})
check("1 new quest: int group keys, reason new-quest, source wh-page",
      q.get("startedBy") == {1: [100]} and q.get("objectives") == {3: [[16686], [16688]]}
      and ("Quest", 500, "name", "new-quest") in reasons and sources["Quest"][500] == "wh-page"
      and any(l.startswith("added 500 Alliance Q") for l in log), str((q, log)))

# 2
db = FakeDB(Quest={500: {"name": "Q"}}, Npc={100: {"name": "Giver"}}, Item={7: {"name": "I"}})
patch, sources, reasons = fresh()
data = {"quests": {"500": quest_entry()},
        "items": {"7": {"quests": [500], "role": "starter", "row": {"startQuest": 500}, "overrides": {}}}}
log = curated.apply_added_quests(patch, sources, reasons, db, data)
check("2 quest in DB retired, nothing emitted",
      all(not patch[k] for k in patch) and any(l.startswith("retired 500") for l in log), str((patch, log)))

# 3
db = FakeDB(Npc={100: {"name": "Giver", "questStarts": [1]}, 101: {"name": "G2", "questStarts": [500], "questEnds": []}})
patch, sources, reasons = fresh()
patch["Npc"][100] = {"questStarts_add": [9]}
sources["Npc"][100] = "trace"
entry = quest_entry(startedBy={"1": [100, 101]}, finishedBy={"1": [101, 999]})
log = curated.apply_added_quests(patch, sources, reasons, db, {"quests": {"500": entry}})
check("3 giver adds only for missing ids, union with trace row, source trace+wh-page",
      patch["Npc"][100]["questStarts_add"] == [9, 500] and "questEnds_add" not in patch["Npc"][100]
      and "questStarts_add" not in patch["Npc"].get(101, {}) and patch["Npc"][101]["questEnds_add"] == [500]
      and sources["Npc"][100] == "trace+wh-page" and 999 not in patch["Npc"]
      and any("999" in l and "warning" in l for l in log), str((patch["Npc"], sources["Npc"], log)))

# 4
db = FakeDB(Item={8: {"name": "Have", "startQuest": 0}, 9: {"name": "Full", "startQuest": 5}})
patch, sources, reasons = fresh()
data = {"quests": {},
        "items": {"7": {"quests": [1], "role": "starter", "row": {"startQuest": 1}, "overrides": {"name": "New Item"}},
                  "8": {"quests": [1], "role": "starter", "row": {"startQuest": 1}, "overrides": {"name": "Ignored"}},
                  "9": {"quests": [1], "role": "starter", "row": {"startQuest": 1}, "overrides": {}}}}
log = curated.apply_added_quests(patch, sources, reasons, db, data)
check("4 items: new -> full row w/ override, DB-empty -> only startQuest, complete -> nothing",
      patch["Item"].get(7) == {"startQuest": 1, "name": "New Item"} and patch["Item"].get(8) == {"startQuest": 1}
      and 9 not in patch["Item"] and ("Item", 7, "name", "new-quest-item") in reasons
      and ("Item", 8, "startQuest", "fill-missing") in reasons and any("item 9 already complete" in l for l in log)
      and sources["Item"][7] == "wh-page", str((patch["Item"], log)))

# 5
db = FakeDB(Npc={100: {"name": "Giver"}})
patch, sources, reasons = fresh()
entry = quest_entry(zoneOrSort=1537, questLevel=60)
entry["overrides"] = {"zoneOrSort": None, "questLevel": 55}
curated.apply_added_quests(patch, sources, reasons, db, {"quests": {"500": entry}})
check("5 override null deletes, value replaces", "zoneOrSort" not in patch["Quest"][500] and patch["Quest"][500]["questLevel"] == 55)

# 6
db = FakeDB(Quest={1: {"name": "a"}, 2: {"name": "b", "requiredClasses": 4}, 3: {"name": "c", "requiredClasses": 0}},
            Npc={100: {"name": "Giver"}})
patch, sources, reasons = fresh()
curated.apply_added_quests(patch, sources, reasons, db, {"quests": {"500": quest_entry(), "501": quest_entry(requiredClasses=7)}})
cr = {"quests": {str(q): {"name": "n%d" % q, "faction": "Alliance", "class": "Druid", "requiredClasses": 1024, "method": "itemset"}
                 for q in (1, 2, 3, 500, 501, 77)}}
log = curated.apply_class_restrictions(patch, sources, reasons, db, cr)
check("6 class restriction: DB-empty applied, never over DB value, added quest filled, existing kept, unknown skipped",
      patch["Quest"][1]["requiredClasses"] == 1024 and sources["Quest"][1] == "class-map"
      and 2 not in patch["Quest"] and patch["Quest"][3]["requiredClasses"] == 1024
      and patch["Quest"][500]["requiredClasses"] == 1024 and sources["Quest"][500] == "wh-page+class-map"
      and patch["Quest"][501]["requiredClasses"] == 7
      and any(l.startswith("skip 2:") for l in log) and any(l.startswith("skip 77: quest not found") for l in log)
      and ("Quest", 1, "requiredClasses", "class-restriction") in reasons, str((patch["Quest"], log)))

# 7
db = FakeDB(Npc={100: {"name": "Giver"}})
patch, sources, reasons = fresh()
entry = quest_entry(questLevel="sixty")
log = curated.apply_added_quests(patch, sources, reasons, db, {"quests": {"500": entry}})
check("7 invalid field type dropped", "questLevel" not in patch["Quest"][500]
      and ("Quest", 500, "questLevel", "invalid-dropped") in reasons and any("questLevel" in l for l in log), str(log))

# 8
check("8a all-(0,0) -> [[-1,-1]]", zone_audit._instance_points([[0, 0], [0.0, 0.0]]) == [[-1, -1]])
check("8b mixed -> (0,0) dropped", zone_audit._instance_points([[0, 0], [12.5, 30.1]]) == [[12.5, 30.1]])
check("8c normal points untouched", zone_audit._instance_points([[1, 2], [3, 4]]) == [[1, 2], [3, 4]])

# 9
s = {"Npc": {1: "wh-tooltip"}}
curated.add_source(s, "Npc", 1, "trace")
curated.add_source(s, "Npc", 2, "class-map")
curated.add_source(s, "Npc", 2, "trace")
curated.add_source(s, "Npc", 2, "wh-page")
check("9 add_source ordering", s["Npc"][1] == "trace+wh-tooltip" and s["Npc"][2] == "trace+wh-page+class-map", str(s))

# 10-18 manual fixes
QFIX = {"kind": "Quest", "id": 3912, "name": "Meet at the Grave", "field": "triggerEnd", "expect": None,
        "value": ["Videre Elixir Used at Gravestone", {"440": [[53.82, 29.07]]}]}
NFIX = {"kind": "Npc", "id": 228956, "name": "Sebastian Jurgens", "field": "spawns",
        "expect": {"440": [[55.29, 95.52]]}, "value": {"440": [[65.01, 125.33]]}}

# 10
db = FakeDB(Quest={3912: {"name": "Meet at the Grave"}})
patch, sources, reasons = fresh()
log = curated.apply_manual_fixes(patch, sources, reasons, db, {"fixes": [QFIX]})
check("10 triggerEnd fix applied, int keys, reason, source manual",
      patch["Quest"].get(3912) == {"triggerEnd": ["Videre Elixir Used at Gravestone", {440: [[53.82, 29.07]]}]}
      and ("Quest", 3912, "triggerEnd", "manual-fix") in reasons and sources["Quest"][3912] == "manual"
      and any(l.startswith("applied Quest 3912") for l in log), str((patch, log)))

# 11
db = FakeDB(Npc={228956: {"name": "S", "spawns": {440: [[55.290001, 95.52]]}}})
patch, sources, reasons = fresh()
patch["Npc"][228956] = {"spawns": {440: [[1, 1]]}, "questStarts_add": [5]}
sources["Npc"][228956] = "trace"
reasons.append(("Npc", 228956, "spawns", "trace-spawns"))
reasons.append(("Npc", 228956, "questStarts_add", "trace-quest"))
log = curated.apply_manual_fixes(patch, sources, reasons, db, {"fixes": [NFIX]})
check("11 spawns replaced, other ops kept, source trace+manual",
      patch["Npc"][228956]["spawns"] == {440: [[65.01, 125.33]]} and patch["Npc"][228956]["questStarts_add"] == [5]
      and sources["Npc"][228956] == "trace+manual" and any("replaces the trace value" in l for l in log)
      and [r for r in reasons if r[:3] == ("Npc", 228956, "spawns")] == [("Npc", 228956, "spawns", "manual-fix")],
      str((patch, sources, log, reasons)))

# 12
db = FakeDB(Quest={3912: {"name": "x", "triggerEnd": ["Videre Elixir Used at Gravestone", {440: [[53.82, 29.07]]}]}},
            Npc={228956: {"name": "S", "spawns": {440: [[65.01, 125.33]]}}})
patch, sources, reasons = fresh()
log = curated.apply_manual_fixes(patch, sources, reasons, db, {"fixes": [QFIX, NFIX]})
check("12 DB already matches -> nothing emitted, two retired",
      all(not patch[k] for k in patch)
      and sum(1 for l in log if l.startswith("retired") and "already matches" in l) == 2, str((patch, log)))

# 13
db = FakeDB(Quest={3912: {"name": "x", "triggerEnd": ["Other", {440: [[1, 1]]}]}},
            Npc={228956: {"name": "S", "spawns": {440: [[60, 60]]}}})
patch, sources, reasons = fresh()
log = curated.apply_manual_fixes(patch, sources, reasons, db, {"fixes": [QFIX, NFIX]})
check("13 DB changed -> nothing emitted, both log changed-since-verification",
      all(not patch[k] for k in patch) and sum(1 for l in log if "changed it since verification" in l) == 2,
      str((patch, log)))

# 14
db = FakeDB()
patch, sources, reasons = fresh()
log = curated.apply_manual_fixes(patch, sources, reasons, db, {"fixes": [QFIX, NFIX]})
check("14 missing entity skipped", all(not patch[k] for k in patch)
      and sum(1 for l in log if l.startswith("skip") and "not in QuestieDB" in l) == 2, str((patch, log)))

# 15
db = FakeDB(Quest={3912: {"name": "x"}})
patch, sources, reasons = fresh()
patch["Quest"][3912] = {"triggerEnd_add": ["a"]}
log = curated.apply_manual_fixes(patch, sources, reasons, db, {"fixes": [QFIX]})
check("15 triggerEnd_add dropped when fix applies", "triggerEnd_add" not in patch["Quest"][3912]
      and "triggerEnd" in patch["Quest"][3912] and any("dropped triggerEnd_add" in l for l in log), str((patch, log)))

# 16
db = FakeDB(Npc={228956: {"name": "S", "spawns": {440: [[55.29, 95.52]]}}})
patch, sources, reasons = fresh()
bad = dict(NFIX, value="oops")
log = curated.apply_manual_fixes(patch, sources, reasons, db, {"fixes": [bad]})
check("16 invalid value dropped", not patch["Npc"] and ("Npc", 228956, "spawns", "invalid-dropped") in reasons,
      str((patch, reasons, log)))

# 17
ik = curated._intkeys_deep
check("17a _same: {1,2} dict vs list", curated._same({1: "a", 2: "b"}, ["a", "b"]))
check("17b _same: None vs {}", curated._same(None, {}))
check("17c _same: within tolerance", curated._same([[1.0, 2.0]], [[1.004, 2.0]]))
check("17d _same: outside tolerance", not curated._same([[1.0, 2.0]], [[1.01, 2.0]]))
check("17e _intkeys_deep", ik({"440": [[1, 2]]}) == {440: [[1, 2]]})

# 18
real = curated.load("manual_fixes.json")
fixes = (real or {}).get("fixes") or []
shape_ok = real is not None and len(fixes) >= 2 and all(
    all(k in e for k in ("kind", "id", "field", "value", "provenance"))
    and all(k in e["provenance"] for k in ("source", "verified", "evidence")) for e in fixes)
expect_rows = {}
for e in fixes:  # a DB in the state each fix was verified against (field = its 'expect')
    row = expect_rows.setdefault(e["kind"], {}).setdefault(int(e["id"]), {"name": e.get("name", "?")})
    if e.get("expect") is not None:
        row[e["field"]] = ik(e["expect"])
db = FakeDB(**expect_rows)
patch, sources, reasons = fresh()
log = curated.apply_manual_fixes(patch, sources, reasons, db, real or {})
check("18 real manual_fixes.json loads and applies to expect-state DB", shape_ok
      and sum(1 for l in log if l.startswith("applied ")) == len(fixes), str(log))

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)

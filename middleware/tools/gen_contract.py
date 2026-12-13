#!/usr/bin/env python3
"""contract.json -> contract_gen.{h,c}

The middleware never hard-codes a project: this generator turns one small JSON
file into the runtime schema that aiui_schema() returns. M and V both include
the generated header, so names, types, ranges and defaults have one source.
"""
import json
import pathlib
import sys

AIUI_MAX_SUBJECTS = 64


def U(name):
    return name.upper()


def main():
    if len(sys.argv) < 3:
        print("usage: gen_contract.py <contract.json> <out_dir>", file=sys.stderr)
        return 2
    spec = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
    out = pathlib.Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)

    max_ram = 6
    if "--max-ram-strings" in sys.argv:
        max_ram = int(sys.argv[sys.argv.index("--max-ram-strings") + 1])
    def by_id(items):
        return sorted(items, key=lambda x: int(x.get("id", 0)))

    subs = by_id(list(spec["subjects"]))
    cmds = by_id(list(spec["commands"]))
    evs = by_id(list(spec["events"]))
    n_screens = int(spec.get("screen_count", 0) or 1)
    if n_screens < 1:
        n_screens = 1

    # Reserved projection entries: the View uses SCREEN to switch screens and
    # emits SCREEN_READY after a screen is built.  They are appended (never
    # declared by users) so the generated ids stay stable for a given contract.
    for reserved, bucket in (("SCREEN", "subjects"), ("SCREEN_READY", "events")):
        if any(str(x.get("name", "")).upper() == reserved for x in (subs if bucket == "subjects" else evs)):
            print(f"error: {reserved} is reserved and must not be declared", file=sys.stderr)
            return 1
    next_sub = max((int(x.get("id", -1)) for x in subs), default=-1) + 1
    next_cmd = max((int(x.get("id", -1)) for x in cmds), default=-1) + 1
    next_ev = max((int(x.get("id", -1)) for x in evs), default=-1) + 1
    subs.append({"name": "SCREEN", "type": "int", "init": 0, "min": 0, "max": n_screens - 1, "id": next_sub})
    evs.append({"name": "SCREEN_READY", "arg": "int", "id": next_ev})
    n_subjects = max((int(x.get("id", 0)) for x in subs), default=-1) + 1
    n_cmds = max((int(x.get("id", 0)) for x in cmds), default=-1) + 1
    n_events = max((int(x.get("id", 0)) for x in evs), default=-1) + 1

    if len(subs) > AIUI_MAX_SUBJECTS:
        print(f"error: {len(subs)} subjects (including SCREEN) > AIUI_MAX_SUBJECTS ({AIUI_MAX_SUBJECTS})", file=sys.stderr)
        return 1
    ram_strings = [s for s in subs if s["type"] == "string" and s.get("storage", "flash") == "ram"]
    if len(ram_strings) > max_ram:
        print(f"error: {len(ram_strings)} RAM string subjects > limit ({max_ram}). "
              f"Use \"storage\": \"flash\" for read-only strings.", file=sys.stderr)
        return 1

    VT = {"int": "AIUI_VAL_INT", "bool": "AIUI_VAL_BOOL", "string": "AIUI_VAL_STR"}

    h = [
        "/* GENERATED from contract.json - do not edit */",
        "#ifndef AIUI_CONTRACT_GEN_H",
        "#define AIUI_CONTRACT_GEN_H",
        "",
        '#include "aiui/schema.h"',
        "",
        f"#define AIUI_CONTRACT_VERSION {spec.get('version', 1)}",
        f"#define AIUI_SCREEN_COUNT {n_screens}",
        "",
        "enum {",
    ]
    for s in subs:
        ident = int(s.get("id", 0))
        name = U(s.get("name", "")) if s.get("name") else f"RESERVED_{ident}"
        h.append(f"    AIUI_SUBJ_{name} = {ident},")
    h.append(f"    AIUI_SUBJ_COUNT = {n_subjects}")
    h.append("};")
    h.append("")
    h.append("enum {")
    for c in cmds:
        ident = int(c.get("id", 0))
        name = U(c.get("name", "")) if c.get("name") else f"RESERVED_{ident}"
        h.append(f"    AIUI_CMD_{name} = {ident},")
    h.append(f"    AIUI_CMD_COUNT = {n_cmds}")
    h.append("};")
    h.append("")
    h.append("enum {")
    for e in evs:
        ident = int(e.get("id", 0))
        name = U(e.get("name", "")) if e.get("name") else f"RESERVED_{ident}"
        h.append(f"    AIUI_EV_{name} = {ident},")
    h.append(f"    AIUI_EV_COUNT = {n_events}")
    h.append("};")
    h.append("")
    h.append("#endif /* AIUI_CONTRACT_GEN_H */")

    c = [
        "/* GENERATED from contract.json - do not edit */",
        '#include "aiui/contract_gen.h"',
        "",
        "static const aiui_subject_desc SUBJECTS[] = {",
    ]
    for s in subs:
        t = s["type"]
        if s.get("reserved"):
            c.append(f'    {{ "", {VT.get(s.get("type", "int"), "AIUI_VAL_INT")}, 0, 0, 0, "", 0 }},')
            continue
        init_i = s.get("init", 0) if t != "string" else 0
        if t == "bool":
            init_i = 1 if s.get("init", False) else 0
        init_s = s.get("init", "") if t == "string" else ""
        str_ram = 1 if (t == "string" and s.get("storage", "flash") == "ram") else 0
        c.append(
            f'    {{ "{s["name"]}", {VT[t]}, {init_i}, {s.get("min", 0)}, {s.get("max", 0)}, "{init_s}", {str_ram} }},'
        )
    c.append("};")
    c.append("")
    c.append("static const char *const CMDS[] = {")
    for x in cmds:
        c.append(f'    "{x.get("name", "")}",')
    c.append("};")
    c.append("")
    c.append("static const char *const EVENTS[] = {")
    for x in evs:
        c.append(f'    "{x.get("name", "")}",')
    c.append("};")
    c.append("")
    c.append("static const aiui_schema_t SCHEMA = {")
    c.append(f"    .version = {spec.get('version', 1)},")
    c.append(f"    .n_subjects = {n_subjects},")
    c.append("    .subjects = SUBJECTS,")
    c.append(f"    .n_cmds = {n_cmds},")
    c.append("    .cmd_names = CMDS,")
    c.append(f"    .n_events = {n_events},")
    c.append("    .event_names = EVENTS,")
    c.append("};")
    c.append("")
    c.append("const aiui_schema_t *aiui_schema(void) { return &SCHEMA; }")

    (out / "contract_gen.h").write_text("\n".join(h) + "\n", encoding="utf-8")
    (out / "contract_gen.c").write_text("\n".join(c) + "\n", encoding="utf-8")
    print(f"gen_contract: {len(subs)} subjects, {len(cmds)} cmds, {len(evs)} events -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

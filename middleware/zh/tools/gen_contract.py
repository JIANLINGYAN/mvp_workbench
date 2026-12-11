#!/usr/bin/env python3
# 契约生成器（v2）：contract.json -> contract_gen.{h,c}
#
# v2 新增：字符串 subject 可以声明 "storage": "ram" | "flash"（默认 flash）。
#   flash = V 用 pointer subject，零拷贝零 RAM
#   ram   = V 分配两块 AIUI_STR_LEN 缓冲，适合会被原地改写的字段
# 生成器会检查 RAM 字符串数量不超过 --max-ram-strings（默认 6）。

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


# 名字转大写，用来拼枚举常量名。
def U(name):
    return name.upper()


# 读 JSON -> 校验数量 -> 生成头文件（枚举）和源文件（运行时表）。
# 字段顺序/类型/范围/默认值/存储策略只在这里定义一次，M 与 V 共用。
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
    subs = spec["subjects"]
    cmds = spec["commands"]
    evs = spec["events"]
    if len(subs) > AIUI_MAX_SUBJECTS:
        print(f"error: {len(subs)} subjects > AIUI_MAX_SUBJECTS ({AIUI_MAX_SUBJECTS})", file=sys.stderr)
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
        "",
        "enum {",
    ]
    for s in subs:
        h.append(f"    AIUI_SUBJ_{U(s['name'])},")
    h.append("    AIUI_SUBJ_COUNT")
    h.append("};")
    h.append("")
    h.append("enum {")
    for c in cmds:
        h.append(f"    AIUI_CMD_{U(c['name'])},")
    h.append("    AIUI_CMD_COUNT")
    h.append("};")
    h.append("")
    h.append("enum {")
    for e in evs:
        h.append(f"    AIUI_EV_{U(e['name'])},")
    h.append("    AIUI_EV_COUNT")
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
        c.append(f'    "{x["name"]}",')
    c.append("};")
    c.append("")
    c.append("static const char *const EVENTS[] = {")
    for x in evs:
        c.append(f'    "{x["name"]}",')
    c.append("};")
    c.append("")
    c.append("static const aiui_schema_t SCHEMA = {")
    c.append(f"    .version = {spec.get('version', 1)},")
    c.append(f"    .n_subjects = {len(subs)},")
    c.append("    .subjects = SUBJECTS,")
    c.append(f"    .n_cmds = {len(cmds)},")
    c.append("    .cmd_names = CMDS,")
    c.append(f"    .n_events = {len(evs)},")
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

#!/usr/bin/env python3
# 契约生成器：contract.json -> contract_gen.{h,c}
#
# 输入是一份很小的 JSON：
#   { "version": 1,
#     "subjects": [{"name":"volume","type":"int","init":32,"min":0,"max":32}, ...],
#     "commands": [{"name":"PUSH"}, ...],
#     "events":   [{"name":"TICK","arg":"int"}, ...] }
#
# 输出两份文件：
#   contract_gen.h  给 M 和 V 用的枚举（AIUI_SUBJ_*/AIUI_CMD_*/AIUI_EV_*）
#   contract_gen.c  实现 aiui_schema()，返回运行时只读表
#
# 为什么用代码生成而不是运行时解析 JSON：
#   - 裸机上不需要 JSON 解析器；
#   - 名字/类型/范围在编译期就能被编译器检查；
#   - 两端 include 同一份生成物，字段顺序永远一致。
#
# 注意：生成物不要手改。要加字段就改 contract.json 重新生成。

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


# 名字转大写，用来拼枚举常量。
def U(name):
    return name.upper()


# 读 JSON、校验数量上限、分别生成头文件和源文件。
# 如果 subject 数量超过 AIUI_MAX_SUBJECTS 会直接报错——
# 与其让运行时静默丢字段，不如在构建时就失败。
def main():
    if len(sys.argv) < 3:
        print("usage: gen_contract.py <contract.json> <out_dir>", file=sys.stderr)
        return 2
    spec = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
    out = pathlib.Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)

    subs = spec["subjects"]
    cmds = spec["commands"]
    evs = spec["events"]
    if len(subs) > AIUI_MAX_SUBJECTS:
        print(f"error: {len(subs)} subjects > AIUI_MAX_SUBJECTS ({AIUI_MAX_SUBJECTS})", file=sys.stderr)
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
        c.append(
            f'    {{ "{s["name"]}", {VT[t]}, {init_i}, {s.get("min", 0)}, {s.get("max", 0)}, "{init_s}" }},'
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

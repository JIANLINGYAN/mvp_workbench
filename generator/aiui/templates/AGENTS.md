# AGENTS.md — aiui project

This project uses the aiui design-first component. Read `docs/WORKFLOW.md` and
`skills/aiui-workflow/SKILL.md` before changing anything.

## Non-negotiables

1. The design source of truth is `design/prototype.spec.json`; never edit
   `design/prototype.html` by hand.
2. Do not generate code before the user explicitly approves the prototype.
3. `contract/`, `ui/`, `panel/`, `tests/scenarios/gen/`, `reference/` are
   deterministic projections. Never edit them by hand; change the spec and
   regenerate.
4. After any spec/build change, approval is invalid. Re-render, ask the user
   again, and re-approve.
5. Never write the user's approval words for them. Quote their exact message in
   `--confirmation`.

## Commands

```bash
aiui status --project . --json
aiui design build --project . --json
aiui design serve --project .          # user reviews the prototype
aiui design shot --project . --json
aiui design check --project . --render --json
aiui design approve --project . --by <you> --confirmation "<user words>" --json
aiui gen --project . --json
aiui gen --project . --check --json
aiui lint --project . --json
```

## Done checklist

- [ ] All blocking grill questions answered in `design/brief.md` and spec.
- [ ] `design check --render` green (spec, shots, scenarios).
- [ ] User explicitly approved; `approval.json` exists with their words.
- [ ] `aiui gen --check` green; `aiui lint` green.
- [ ] Unimplemented items are listed honestly (no fake build/test claims).

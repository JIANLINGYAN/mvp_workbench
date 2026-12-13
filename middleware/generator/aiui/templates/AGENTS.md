# AGENTS.md — aiui project

This project uses the aiui design-first component. Read the component's
`middleware/docs/WORKFLOW.md` and `middleware/skills/aiui-workflow/SKILL.md`
before changing anything (under `.aiui/component/` when installed).

## Non-negotiables

1. The design source of truth is `design/prototype.spec.json`; never edit
   `design/prototype.html` by hand.
2. Do not generate code before the user explicitly approves the prototype.
3. `contract/`, `ui/`, `panel/`, `tests/scenarios/gen/`, `reference/` are
   deterministic projections. Never edit them by hand; change the spec and
   regenerate. Generated C is split per screen under `ui/src/screens/`; use
   `aiui gen --plan` before updating an existing project.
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
aiui gen --project . --plan --json      # incremental preview
aiui lint --project . --json
aiui build --project . --json
aiui test --project . --json
aiui verify --project . --json
aiui acceptance package --project . --json
```

## Done checklist

- [ ] All blocking grill questions answered in `design/brief.md` and spec.
- [ ] `design check --render` green (spec, shots, scenarios).
- [ ] User explicitly approved; `approval.json` exists with their words.
- [ ] Input mode/touch answered (`q_input`) and recorded in `meta.touch`.
- [ ] `aiui gen --check` green; `aiui lint` green.
- [ ] `aiui build/test/verify` green; generated C tests include `test_input`.
- [ ] Human acceptance package built; the human (not the agent) clicks Accept.
- [ ] Unimplemented items are listed honestly (no fake build/test claims).

# AGENTS.md — aiui project

This project uses the aiui design-first component. Read the component's
`middleware/docs/WORKFLOW.md` and `middleware/skills/aiui-workflow/SKILL.md`
before changing anything (under `.aiui/component/` when installed).

## Non-negotiables

1. **Live path is the default**: the design source of truth is
   `design/app.ui.xml` (AIUI-UI-MARKUP v1; a first draft may come from
   `design/draft.ui.xml`). Never write HTML/CSS/JS, `rules_js`, or free-form C
   in the markup. Legacy HTML projects (`design/prototype.spec.json` →
   `design/prototype.html`) are compatibility only and are flagged `GATE_LEGACY`
   (`L009`); do not create new HTML approvals.
2. Approval is **human-only in the live console**. The human opens
   `aiui live --project .`, reviews the real LVGL frames, types their own
   approval words and clicks Approve; the console writes
   `design/approved/receipt.json`. The agent only runs
   `aiui design approve --project . --receipt design/approved/receipt.json --json`
   to freeze it. Never run `design approve --confirmation ...` (rejected:
   `E_GATE`/`GATE_RECEIPT`), never `POST /api/approve`, never fabricate or edit
   `receipt.json` / the receipt ledger. MCP has no approve tool; only
   `aiui_design_request_approval` (returns the console URL).
3. `contract/`, `ui/`, `panel/`, `tests/scenarios/gen/`, `reference/` and the
   live `ui.bin`/sandbox are deterministic projections. Never edit them by hand;
   change the markup and regenerate (`aiui extract` / `aiui gen`). Use
   `aiui gen --plan` before updating an existing generated project.
4. After any design/build change, approval is invalid. Re-run `aiui live`, ask
   the human to review again, get a new receipt, and re-approve.
5. Never write the user's approval words for them. Do not approve on the user's
   behalf; `--confirmation` alone cannot approve.
6. Run `aiui live scenario` **before** manual interaction: scenarios execute
   from the current state (no reset endpoint yet).

## Commands (live — default)

```bash
aiui status --project . --json
aiui live --project . --sim real            # start the console; human reviews + approves
aiui live status/send/shot/scenario/inspect/apply --url <url> --json
aiui live shot --url <url> --name home_idle --screen home --json
aiui live scenario --url <url> --name temp_buttons --json
aiui live --url <url> --record start|stop --save design/traces/<name>.json  # via `live scenario`
aiui design approve --project . --receipt design/approved/receipt.json --json
aiui design reopen --project . --reason "design changed" --json
aiui extract --project . --json
aiui lint --project . --json
aiui gen --project . --check --json
```

## Commands (legacy HTML + generated C — compatibility)

```bash
aiui design build --project . --json
aiui design serve --project .          # user reviews the HTML prototype
aiui design shot --project . --json
aiui design check --project . --render --json
aiui gen --project . --json            # legacy: projects contract/IR/panel/scenarios/C
aiui gen --project . --plan --json     # incremental preview
aiui build --project . --json
aiui test --project . --json
aiui verify --project . --json
aiui acceptance package --project . --json
```

Live projects currently stop at the receipt + `contract`/`IR`/`ui.bin`
projections (`gen` reports `firmware codegen pending`); `build/test/verify` and
`acceptance package` still belong to the legacy HTML → generated-C path.

## Done checklist

- [ ] All blocking grill questions answered in `design/brief.md` / markup.
- [ ] Live: human approved in the console; `design/approved/receipt.json` +
      `approval.json` (`mode: "live"`) exist with their words; trace recorded;
      screenshots reviewed; coverage complete or explicitly waived.
- [ ] `design approve --receipt` frozen the receipt; no `--confirmation` shortcut.
- [ ] `aiui lint` green (audit `L020`–`L027`); `aiui extract` / `aiui gen --check`
      green (`up_to_date=true`); `aiui design check` green.
- [ ] Legacy only: `aiui gen --check`/`lint`/`build`/`test`/`verify` green; human
      (not the agent) clicks Accept in the acceptance package; `GATE_LEGACY`
      warning acknowledged as a migration gap.
- [ ] Unimplemented items are listed honestly (no fake build/test claims, no
      hand-edited generated artifacts or receipts).

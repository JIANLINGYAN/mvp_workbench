# Native human review app

`sim_review` is built by `aiui build`/`aiui acceptance package` from:

- `review_main.c` — one SDL window, device viewport left, panel right;
- `review_panel.c` — generic renderer for `ui/src/review_panel_gen.c` descriptors;
- generated `ui/src/review_panel_gen.c` — controls/labels/groups/checklist derived
  from `panel/panel.json` v2.

```bash
SDL_VIDEODRIVER=dummy build/sim_review --selftest
SDL_VIDEODRIVER=dummy build/sim_review --shot out.png
build/sim_review              # human window (resizable; panel scrolls)
```

The panel is **not** the developer Web panel; it is the human acceptance surface.

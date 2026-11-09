# MVP application layer

- `runtime/` — **project-agnostic** nav / presenter / view helpers (`mvp_*.c`, public `app_nav.h`, `app_presenter.h`, …).
- Per-project generated sources live in `projects/<Project>/mvp/` (created by `core.generator` from `project.json`).

Do **not** put game- or product-specific screens/cmds/score here.

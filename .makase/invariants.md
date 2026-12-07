# Invariants

## 002: Show how many are left

The remaining count is derived at render time from the in-memory `todos` list by counting entries whose existing `done` flag is false (`remaining()` in `app/main.py`) and is written into the server-rendered page by `render()`, so every add or mark-done is reflected on the next request with no client code; do not replace this with a stored or cached counter, or update only some mutation paths, because the displayed number would drift from the list. Keep the exact wording of the line: `Nothing left` when none remain (never `0 left`), `1 left` for one, and `N left` otherwise, because the spec and its `TestClient` tests depend on those strings; the tests were written first and failed before the line existed, which is why they prove the rendered output rather than an incidental match. Details: `.makase/specs/002-show-how-many-are-left/spec.html` and `tasks.html`.

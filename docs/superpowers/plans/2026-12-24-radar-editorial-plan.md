# Radar editorial research implementation plan
Goal: make discovery visible and task-oriented while keeping every existing capability.
Architecture: shared discovery section metadata and link parsing, a compact Radix tabbed research board, a home shortcut strip and scoped global CSS refinements.
Spec: docs/superpowers/specs/2026-12-24-radar-editorial-design.md
- [ ] Test valid and invalid section deep links; all four shortcuts; fake videos have no watch/thumbnail URLs.
- [ ] Replace the existing opportunities layout, retaining API fetch, state, region filters, methodology and no-ad boundary.
- [ ] Add discovery navigation and shortcuts; preserve home data, current tab state and ad slots. Ensure existing views remain directly navigable.
- [ ] Apply scoped style changes, preview at desktop and phone widths, validate keyboard tabs and empty/demo state.
- [ ] Run existing tests and lint; deploy only to a separate preview branch.

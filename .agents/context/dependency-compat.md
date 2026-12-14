# Keeping the theme working with new Sphinx, docutils and Python releases

Living context for agents. Don't delete it when a pull request merges:
add new decisions, mark old ones as replaced and say why.

## Scope

- We support new releases of **Sphinx, docutils and Python**.
  This means version pins (`setup.cfg`), the test matrix (`tox.ini`, `.circleci/config.yml`),
  the supported versions table in `docs/development.rst`, and the changelog.
- **CSS and JavaScript are out of scope for now.**
  The front-end toolchain (webpack 4, node-sass, Node 14) is outdated
  and rebuilding `sphinx_rtd_theme/static/` isn't reliable yet.
  Don't change `src/` or the compiled assets, and don't fix style bugs as part of a compatibility change.
  If a new dependency version breaks the rendering, report it with screenshots. Don't patch it.

## Decisions

- 2026-12: A new dependency version is compatible when:
  1. `pytest tests/` passes,
  2. `docs/` builds (the errors in `docs/demo/demo.rst` are intentional), and
  3. `bin/visual_diff.py` shows no unexpected change between the last supported version and the new one.
  Any visual difference is reported to the maintainer, who decides whether it's acceptable.
- 2026-12: Visual checks are done by the agent, with `bin/visual_diff.py`.
  Agents read the crops themselves instead of asking a person to look.
- 2026-12: Keep `docutils` and `sphinx` upper bounds (`<0.24`, `<10`).
  Raise them only after the checks above pass with the new version.

## Findings

- 2026-12, Sphinx 9.2.0, docutils 0.22.4 → 0.23.1 (Python 3.13):
  built HTML is byte-for-byte identical, so no visual differences on the 20 pages of `docs/`.
  The same is true for docutils 0.21.2 → 0.23.1, and for the full jump from
  Python 3.13 + Sphinx 9.0.4 + docutils 0.22.4 to Python 3.14 + Sphinx 9.2.0 + docutils 0.23.1.
- 2026-12, Sphinx 8.2.3 → 9.2.0 (docutils 0.22.4), for reference:
  Sphinx 9 renders `.property` in signatures as `<span>` instead of `<em>`
  (so `= 1` on attributes and `class` before class names are no longer italic),
  and loads MathJax 4 instead of 3. These come from Sphinx and the theme doesn't need to change.
- Tests pass on Python 3.14.6 and 3.15.0b4 with Sphinx 9.2.0 and docutils 0.23.1.

## Related

- Issue #1708, pull requests #1712 (docutils 0.23) and #1713 (Sphinx dev only on Python ≥ 3.13).

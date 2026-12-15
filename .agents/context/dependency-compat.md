# Compatibility with new Sphinx, docutils and Python releases

Pull requests: #1715 (Sphinx 9.1 and 9.2, Python 3.15, Sphinx dev only on Python ≥ 3.13, agent instructions),
#1712 (docutils `<0.24`), #1716 (#1712 plus Sphinx 7.3 and 7.4 pins),
#1717 (release 3.1.1rc1, `npm ci` in the release steps).
Related: issue #1708, pull request #1713 (Sphinx dev only on Python ≥ 3.13, closed as superseded by #1715).

## What it is

Keeping the theme working with new releases of Sphinx, docutils and Python:
the version pins in `setup.cfg`, the test matrix in `tox.ini` and `.circleci/config.yml`,
the supported versions table in `docs/development.rst`, and the changelog.

## Decisions

- **A new dependency version is compatible when** `pytest tests/` passes,
  `docs/` builds (the errors in `docs/demo/demo.rst` are intentional),
  and a visual comparison of the built docs, before and after, shows no unexpected change.
  Any visual difference goes to the maintainer, who decides whether it's acceptable. (Manuel)
- **The comparison that matters is old set against new set:** the previous Sphinx with the docutils it used
  (the last release's set, e.g. Sphinx 9.0.4 + docutils 0.22.4 for 3.1.0) against the newest Sphinx
  with the newest docutils. Any visual change between those two is what must be caught.
  Comparisons that change one dependency at a time only help find the cause of a change. (Manuel)
- **The agent does the visual comparison** and shows the person only the differences it found,
  one by one, so they review each difference instead of every page. (Manuel)
- **Keep an upper bound on docutils and on Sphinx** (in `setup.cfg`),
  and raise each one only after a new version meets the criteria above.
  This follows the pattern the repo already uses. (Manuel)
- **CSS and JavaScript are out of scope for now.**
  The front-end toolchain (webpack 4, node-sass, Node 14) is outdated,
  so rebuilding `sphinx_rtd_theme/static/` isn't reliable yet.
  Don't change `src/` or the compiled assets, and don't fix style bugs in a compatibility change.
  If a new version breaks the rendering, report it with screenshots instead of patching it.
  (Proposed by the agent, accepted by Manuel.)
- **Rebuilding the assets in a release is fine with the same tools** (Node 14.20, `npm ci`),
  which give output identical to the committed assets. If those tools can't be used, review the rebuild in depth.
  This narrows the CSS and JavaScript decision above to changing `src/`. (Manuel)
- **The visual comparison script stays out of the repo.** It's a review tool, not part of the test suite. (Manuel)

## Implementer's calls

- Sphinx 9.1 is tested on Python 3.12–3.15 and Sphinx 9.2 only on 3.13–3.15, matching their minimum Python versions.
- Python 3.15 runs the same Sphinx factors as 3.14 (8.1 to 9.2, latest and dev); all pass on 3.15.3.

## Known gaps

- The tests in `tests/test_builders.py` check that the builders run and that a few elements
  (search, toctree) are in the HTML; they don't check the rendering. The visual comparison covers that.

## Map of the code

- `setup.cfg`: `install_requires` holds the docutils and Sphinx bounds.
- `tox.ini`: one factor per Sphinx minor version (`sphinx91`, `sphinx92`, ...) and `sphinxdev` for Sphinx's master branch.
- `.circleci/config.yml`: lists, per Python job, the Sphinx factors to run; keep it in step with `tox.ini`.
- `docs/development.rst`: the supported versions table.
- `docs/changelog.rst`: one entry per release.

## Traps

- Sphinx 9.1 needs Python ≥ 3.12, and Sphinx 9.2 and Sphinx's master branch need ≥ 3.13,
  so `sphinxdev` only runs on Python 3.13 and later. #1715 took this from #1713.
- Every `sphinxNN` factor in the envlist needs its own deps line in `tox.ini`.
  Without one, tox installs the newest Sphinx the Python version allows and the job still passes,
  so the old version silently stops being tested. `sphinx73` and `sphinx74` had no line until December 2026.
- npm 6 (Node 14) running as root drops privileges for install scripts, which then run under the system Node
  and fail with "Cannot find module .../install.js". Use `npm ci --unsafe-perm` as root, or a normal user.
- `bump2version` fails on Python 3.13 and later (`No module named 'sre_constants'`):
  run it as `uvx --python 3.12 bump2version ...`. It doesn't touch `package-lock.json`; update its top `version` by hand.
- Sphinx 9.0 and 9.1 require `docutils<0.23`, so only Sphinx 9.2 and later test docutils 0.23.
- The local `uv` may only know Python 3.15.0b4. `uvx uv@latest python install 3.15` gets the final release, and tox-uv picks it up.
- Inside a Claude Code sandbox the proxy blocks GitHub archive downloads, so `sphinxdev` fails to install through tox.
  Clone Sphinx with git and `uv pip install` it into the tox env instead.
- CircleCI uses tox 3.27, which needs setuptools to build the sdist: run it locally with
  `uvx --with setuptools --from 'tox~=3.27' tox -e ...`.
- Subagent worktrees can start from `master` instead of the feature branch; check `git log` first.
- In visual comparisons, wait for MathJax to finish before the screenshot: await `MathJax.startup.promise`,
  then `MathJax.typesetPromise()`, then fonts and two animation frames. `startup.promise` alone isn't enough.
  Otherwise the pages in `demo/` shift by a pixel or more around equations, or change width at 400 px,
  and look like a change.
  Rerun any pixel-only difference with identical HTML before reporting it; so far every one was noise.
- Sphinx 9 renders `.property` in signatures as `<span>` instead of `<em>`
  (`= 1` on attributes and `class` before class names are no longer italic) and loads MathJax 4 instead of 3.
  These changes come from Sphinx, so the theme doesn't need to do anything.

## How to check

- `tox -e py314-sphinx92`, or another factor from `tox.ini`.
- Build the docs with the last release's set and with the newest set, and compare the HTML and
  full-page screenshots at 1280 px and 400 px (see Decisions).
- Last results (December 2026), all on the 20 pages of `docs/`, with intersphinx and MathJax loading:
  - Against 3.1.0's set (Python 3.13 + Sphinx 9.0.4 + docutils 0.22.4), these give identical HTML and screenshots:
    Sphinx 9.1.1 + docutils 0.22.4; Sphinx 9.2.0 + docutils 0.22.4;
    Python 3.14.11 + Sphinx 9.2.0 + docutils 0.23.1; Python 3.15.3 + Sphinx 9.2.0 + docutils 0.23.1.
  - With Sphinx 9.2.0, docutils 0.22.4 → 0.23.1 gives identical HTML and screenshots.
  - Before #1712 (docutils `<0.23`), all Sphinx factors from 8.1 to master passed on Python 3.15.3.
  - With docutils `<0.24`, these tox envs pass: py311-sphinx80, py312-sphinx82, py312-sphinx91, py313-sphinx90,
    py313/314/315-sphinx92, py315-sphinxlatest and py315 with Sphinx master;
    py39–py313 with sphinx73 (Sphinx 7.3.7) and sphinx74 (Sphinx 7.4.7), and py313-sphinx{73,74} under tox 3.27.
    Python 3.8 is left to CircleCI. docutils 0.23.1 is installed only with Sphinx 9.2, latest and master
    on Python 3.13 and later; the rest keep 0.21 or 0.22.
- Not this feature, but checked: with unchanged sources, rebuilding the assets as the release process does
  (Node 14.20.0, `npm ci`, `npm run build`) gives a `sphinx_rtd_theme/static/` byte-identical to the committed one,
  and `package-lock.json` stays the same (Linux x64).

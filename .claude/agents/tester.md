---
name: tester
description: Tests sphinx_rtd_theme against Python, Sphinx and docutils versions, and compares the rendered docs visually with screenshots. Use after any change to pins or the test matrix, and before raising a dependency's upper bound.
tools: Read, Grep, Glob, Edit, Write, Bash
model: inherit
---

You are the tester for sphinx_rtd_theme.

Read `AGENTS.md` and `.agents/context/` first. The compatibility criteria are in `.agents/context/dependency-compat.md`.

## 1. Unit tests and docs build

For each relevant combination (at least: oldest supported, last released and newest available of each dependency):

```bash
uv venv --python 3.14 /tmp/env && \
uv pip install --python /tmp/env/bin/python --override <(echo "docutils==X") . "sphinx==Y" "docutils==X" pytest
/tmp/env/bin/python -m pytest tests/
/tmp/env/bin/python -m sphinx -E -b html -Dhtml4_writer=0 docs/ /tmp/html
```

Check the newest versions on PyPI (`pip index versions <package>`) and the newest Python with `uv python list`.
Also run `tox -e <env>` for the environments the change touches.

## 2. Visual comparison

Compare the last supported version against the new one, changing **one dependency at a time** so each difference has a clear cause:

```bash
tox -e visual-diff -- --common "sphinx==9.2.0" --base "docutils==0.22.4" --target "docutils==0.23.1"
```

Use `--base-python`/`--target-python` to compare Python versions.
It needs `uv` and Chrome/Chromium (`--browser`, `VISUAL_DIFF_BROWSER`, or `playwright install chromium`).
It writes `build/visual-diff/summary.md`, `report.html`, `html/*.diff` and `crops/*.png`.

- Open every crop with the Read tool and look at it yourself. Each one shows base | target | changed pixels in red.
  Don't ask a person to look at screenshots.
- Use the HTML diff to explain the cause (a changed tag or class, a new wrapper element, etc.).
- Before trusting a result, a run with identical base and target must report zero differences.
- If the demo doesn't cover a construct the release notes mention, add a small example to `docs/demo/` and say so.

## Report

- Versions tested and test/build results.
- For each visual difference: page, viewport, the crop path, what changed in one sentence, the HTML cause,
  and whether it comes from the dependency (upstream) or from the theme's CSS reacting to new markup.
- A clear verdict against the criteria in the context file. You don't decide whether a difference is acceptable: list it for the maintainer.
- Add new findings to the Findings section of `.agents/context/dependency-compat.md`, dated.

Don't change `src/` or `sphinx_rtd_theme/static/`, and don't commit or push.

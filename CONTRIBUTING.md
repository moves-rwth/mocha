# Contributing to MoChA

Bug reports, documentation improvements, and code contributions are welcome.
Use the [issue tracker](https://github.com/moves-rwth/mocha/issues) for bugs
and feature requests. For a bug report, include a small reproducing example,
the expected result, the actual result, and your Python and MoChA versions.

## Set up a development environment

Use Python 3.11 or later. CI is configured to test Python 3.11 through 3.15
on Ubuntu. Run these commands from the repository root.

On Linux or macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

On Windows, using PowerShell:

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
```

Install an editable checkout with visualisation support and the development
tools:

```bash
python -m pip install -e '.[visualization,typecheck]'
python -m pip install build twine
```

An editable installation makes source changes available without reinstalling
the package. The development tools are separate from MoChA's runtime
dependencies.

Install the [Graphviz executables](https://graphviz.org/download/) separately
and make sure `dot` is on your `PATH`:

```bash
dot -V
```

The Python `graphviz` dependency does not install these executables.

## Run the tests

```bash
python -m unittest discover -s tests -v
```

Inspect any skipped tests: rendering tests require `dot`. Add focused
regression tests when fixing a behavioral bug. For algorithm changes,
include the model assumptions and an example that exercises the change.

## Check library types

```bash
python -m mypy
```

The configuration in `pyproject.toml` checks all of `src/mocha` in strict mode,
targeting Python 3.11. The `typecheck` extra supplies mypy and the JSON Schema
stubs. A Graphviz-only override lets mypy read that dependency's partial
source annotations; checking calls to Graphviz is limited by those annotations.
CI runs the same library check.

## Check the typing example

```bash
python examples/typed_usage.py
python -m mypy --strict examples/typed_usage.py
```

The example uses the public API to build an integer-state transition system.
`typing.assert_type` checks that type inference preserves integer states in
the reachability result. The ordinary `assert` checks the reachable values
at runtime. Expected output is `Reachable states: [0, 1, 2]`, and mypy should
report no issues.

This checks the consumer example, rather than type-checking the entire
library. To verify the type information in a distribution, repeat it against
the installed wheel as described in the [release guide](docs/releasing.md#validate-the-release-artifacts).

## Prepare a release

See the [release guide](docs/releasing.md) for version updates, artifact
validation, and publication.

## Submit a pull request

Keep the change focused and explain the resulting behavior and how you
checked it. Update the README, relevant guides in `docs/`, and changelog when
the public behavior changes.
Include examples or counterexamples where they help explain an algorithm
change. CI runs on pull requests and on pushes to `main`.

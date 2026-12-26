# Contributing

Thanks for helping. The project is small on purpose, so a change is usually a few lines and one test.

## Set up

```
git clone https://github.com/Celestial317/api-grimoire
cd api-grimoire
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"     # on macOS and Linux: .venv/bin/pip
```

## Before you open a pull request

```
python -m pytest        # all tests must pass
ruff check src tests    # no lint errors
```

## Ground rules

- **Deterministic.** The same input must always give the same output, in the same order. No models, no network, no random ordering from sets.
- **No new dependencies.** PyYAML is the only one. Use the standard library.
- **Python 3.9 and newer.** Do not use syntax or modules that need a newer version.
- **Never guess.** If a call cannot be understood, report it as could not check. A missed call is better than a false alarm.
- **A fix needs a test.** Put a short sample of the code that went wrong into the tests, next to similar ones.
- **Keep it short.** Small functions, clear names, a comment only where the reason is not obvious.
- **Update the docs.** A user-facing change needs a line in `CHANGELOG.md` and, if it changes a command, in the README.

## Where things live

The README has a table of every file and its one job. Adding support for a new way of calling an API usually means one method on `FileScan` in `call_finder.py` plus a test in `tests/test_call_finder.py`. How functions, scopes and variables are understood is in `functions.py`, tested in `tests/test_functions.py`.

## Reporting a bug

Open an issue with the smallest piece of code and spec that shows it, the command you ran, and what you expected. Please do not paste private code.

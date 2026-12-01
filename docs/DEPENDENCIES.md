# Referencing fm1-base

`fm1-base` is a Git submodule pinned to upstream main commit `0a31f39`. Its nested BSP also uses its upstream repository. No build step patches either checkout.

```sh
tools/setup-local.sh
tools/build-local.sh --all
tests/run-tests.sh --no-build
```

The wrappers initialize missing submodules. They preserve existing checkouts rather than resetting them on every build. To use another initialized checkout, set `FM1_BASE=/absolute/path/to/fm1-base`; its revision is then your responsibility. The wrapper validates the files it needs and does not fetch, reset or modify that external checkout.

```sh
BASE=$(tools/prepare-base.sh)
.venv/bin/python "$BASE/tools/fm1_install.py" --info
```

After changing the pin, rebuild all targets, run the app tests and validate the physical USB behavior before claiming hardware compatibility. Commit the new gitlink with its app adaptations. [The migration record](UPSTREAM-MIGRATION.md) lists the retired fork features and current validation limits.

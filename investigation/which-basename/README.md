# Can pyenv which drop its basename process?

Use Bash expansion for ordinary absolute version paths. Replacing the call unconditionally with `${version_path##*/}` changes the value that plugins see. In the guarded version below, an installed-version lookup with pyenv-virtualenv enabled went from one `basename` process to zero on Linux and macOS.

## Where the path comes from

In the merged command, an explicitly installed version retains the spelling supplied by the caller, including nested names, aliases and trailing slashes. A prefix such as `3.11` takes a second route through `pyenv-prefix`, which can resolve it to `3.11.9`. The assignment runs only when a hook was discovered and the last iteration left a nonempty path. A failed lookup can still reach it. [Merged call and its inputs](https://github.com/pyenv/pyenv/blob/0d59b8fb3e099796e88ec77fc3cd8415b54f1553/libexec/pyenv-which#L80-L118) · [Prefix resolution](https://github.com/pyenv/pyenv/blob/0d59b8fb3e099796e88ec77fc3cd8415b54f1553/libexec/pyenv-prefix)

| Reached through `pyenv which` | Current hook input | Plain Bash suffix |
|---|---|---|
| Installed `3.12.5/envs/weave env///` | `weave env` | empty |
| Installed directory named `line` followed by a newline | `line` | `line` plus the newline |
| Failed lookup with `--nosystem` where the system Python prefix resolves to `/` (Linux fixture) | `/` | empty |
| Relative `PYENV_ROOT=-root` and absolute hook search directories | `basename` rejects the option-like operand before hooks run | command succeeds |

Two separate operations explain the first two rows. The utility removes trailing slashes before extracting the final component. Bash command substitution also removes trailing newlines from the utility's output. Parameter expansion alone does neither. POSIX leaves the handling of exactly `//` implementation-defined. [POSIX basename](https://man7.org/linux/man-pages/man1/basename.1p.html) · [Bash command substitution](https://www.gnu.org/software/bash/manual/html_node/Command-Substitution.html)

## A process-free variant and a smaller change

I tested an all-Bash variant that trims trailing slashes while retaining the root, extracts the final component, and removes trailing newlines. It matched every tested absolute Unix operand on both runners. It changed the exit status for the reachable `-root` case. The operand tests also found a platform difference on Windows Git Bash, where the external utility treats a backslash as a separator.

This is the candidate I would use inside the existing hook guard. It keeps the external utility for unusual spellings and lets ordinary lookups take the short path.

```bash
case $version_path in
  [!/]*|*/|*\\*|*$'\n') version="$(basename "$version_path")" ;;
  *) version=${version_path##*/} ;;
esac
```

## Measurements

The test invoked the public `pyenv which` command against temporary version directories. The actual plugin's three `which` hooks were discovered through pyenv. An observer captured the incoming version byte for byte before those hooks ran. For the two executable-fallback cases, the plugin successfully selected the base environment's `python3.12-config` and a system-site-packages command. The comparison checked exit status, standard output, standard error and hook input. [Pinned plugin hooks](https://github.com/pyenv/pyenv-virtualenv/tree/88e2fc56ccaddc4d702938473257ac0208dad078/etc/pyenv.d/which)

| | Ubuntu 24.04, Bash 5.2.21 | macOS 15, Apple Bash 3.2.57 |
|---|---:|---:|
| End-to-end cases matching the merged command, guarded variant | 24/24 | 23/23 |
| End-to-end differences, plain suffix / all-Bash normalization | 8 / 1 | 7 / 1 |
| Operand comparisons, guarded variant, across C and UTF-8 locales | 720/720 | 720/720 |
| Upstream `which.bats` and `exec.bats`, original / guarded | 31/31 each | 31/31 each |
| Median time for an installed version, original → guarded, 15 alternating pairs | 14.771 → 13.928 ms | 43.651 → 42.833 ms |

With the plugin enabled, installed-version and version-prefix lookups went from one `basename` call to zero. A trailing-slash lookup retained one call, and a direct system hit used zero in both builds. The timing runs used the normal executable path with the observer and counter removed. [Linux raw measurements](results/ubuntu-24.04.json) · [macOS raw measurements](results/macos-15.json) · [CI run](https://github.com/sqa2022/pyenv/actions/runs/47637019171)

## Reproduce

Run these commands from this branch on Linux or macOS. The driver checks the plugin and pyenv revisions. Add `--bats /path/to/bats/bin/bats` to run the upstream suites with the project's Bats v1.10.0.

```sh
git clone https://github.com/pyenv/pyenv-virtualenv.git /tmp/pyenv-virtualenv-study
git -C /tmp/pyenv-virtualenv-study checkout 88e2fc56ccaddc4d702938473257ac0208dad078
python3 investigation/which-basename/check.py /tmp/pyenv-virtualenv-study --out /tmp/pyenv-which-results.json
```

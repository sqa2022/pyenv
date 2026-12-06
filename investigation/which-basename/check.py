"""Exercise the merged command, two replacements and the actual pyenv-virtualenv hooks."""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import statistics
import subprocess
import tempfile
import time


ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
CORE = "0d59b8fb3e099796e88ec77fc3cd8415b54f1553"
PLUGIN = "88e2fc56ccaddc4d702938473257ac0208dad078"
ORIGINAL = '  version="$(basename "$version_path")"'
PLAIN = '  version=${version_path##*/}'
NORMALIZED = r"""  while [[ $version_path == ?*/ ]]; do version_path=${version_path%/}; done
  if [[ $version_path == / ]]; then version=/; else version=${version_path##*/}; fi
  while [[ $version == *$'\n' ]]; do version=${version%$'\n'}; done"""
GUARDED = r"""  case $version_path in
    [!/]*|*/|*\\*|*$'\n') version="$(basename "$version_path")" ;;
    *) version=${version_path##*/} ;;
  esac"""


def git(directory, *args):
    return subprocess.check_output(["git", "-C", str(directory), *args])


def install_variant(source, destination, merged, replacement):
    shutil.copytree(source / "libexec", destination / "libexec", symlinks=True)
    shutil.copytree(source / "pyenv.d", destination / "pyenv.d", symlinks=True)
    (destination / "bin").mkdir()
    (destination / "bin" / "pyenv").symlink_to("../libexec/pyenv")
    assert merged.count(ORIGINAL) == 1
    (destination / "libexec" / "pyenv-which").write_text(merged.replace(ORIGINAL, replacement))


def executable(directory, name):
    directory.mkdir(parents=True, exist_ok=True)
    file = directory / name
    file.write_text("#!/bin/sh\nexit 0\n")
    file.chmod(0o755)
    return file


def hook(directory, name, contents):
    folder = directory / "which"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(contents)


def cmd(exe, args, env, where, *, check=False):
    return subprocess.run([str(exe), *args], cwd=where, env=env, capture_output=True, check=check)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("plugin", type=Path, help="checkout of the pinned pyenv-virtualenv revision")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--pairs", type=int, default=15)
    parser.add_argument("--bats", type=Path, help="optional path to the project's Bats 1.10.0 runner")
    args = parser.parse_args()
    plugin = args.plugin.resolve()
    if git(plugin, "rev-parse", "HEAD").decode().strip() != PLUGIN:
        raise SystemExit("Use pyenv-virtualenv " + PLUGIN)
    merged = git(ROOT, "show", CORE + ":libexec/pyenv-which").decode()
    if (ROOT / "libexec" / "pyenv-which").read_text() != merged:
        raise SystemExit("Run on the pinned pyenv source")
    if args.pairs < 2:
        raise SystemExit("At least two alternating pairs are needed.")

    bash = subprocess.check_output(["/bin/bash", "-c", 'printf %s "$BASH_VERSION"']).decode()
    system = platform.system()
    locales = ["C", "en_US.UTF-8" if system == "Darwin" else "C.UTF-8"]
    matrix = []
    for language in locales:
        env = dict(os.environ, LC_ALL=language)
        verify_locale = subprocess.check_output(["locale", "charmap"], env=env).decode().strip()
        if language != "C" and verify_locale.lower().replace("-", "") != "utf8":
            raise AssertionError((language, verify_locale))
        result = subprocess.run(["/bin/bash", str(HERE / "operands.bash")], env=env, check=True, capture_output=True, text=True)
        matrix.append(result.stdout.strip())
        print(matrix[-1], flush=True)

    results, timings = [], {}
    with tempfile.TemporaryDirectory(prefix="pyenv-basename-") as tmp:
        scratch = Path(tmp).resolve()
        variants = {key: scratch / key for key in ("upstream", "plain", "normalized", "guarded")}
        for key, replacement in (("upstream", ORIGINAL), ("plain", PLAIN), ("normalized", NORMALIZED), ("guarded", GUARDED)):
            install_variant(ROOT, variants[key], merged, replacement)

        root = scratch / "install"
        versions = root / "versions"
        (root / "plugins").mkdir(parents=True)
        (root / "plugins" / "pyenv-virtualenv").symlink_to(plugin, target_is_directory=True)
        base = versions / "3.12.5"
        venv = base / "envs" / "weave env"
        for name in ("3.11.9", "3.11.8", "3.12.5", "3.12.5/envs/weave env", "-tag", "a[1]*", "line\n", "line\n\n", "mid\nline", "café", "back\\slash"):
            executable(versions / name / "bin", "study-hit")
        (versions / "alias").symlink_to(venv, target_is_directory=True)
        (venv / "bin" / "activate").touch()
        (venv / "pyvenv.cfg").write_text("home = " + str(base / "bin") + "\ninclude-system-site-packages = true\n")
        fallback = executable(base / "bin", "python3.12-config")
        executable(base / "bin", "study-base-only")

        probe = scratch / "probe"
        hook(probe, "00-capture.bash", 'if [[ $PYENV_COMMAND == "$STUDY_COMMAND" ]]; then printf "%s\\0" "$version" > "$STUDY_CAPTURE"; fi\n')
        countdir = scratch / "counter"
        countdir.mkdir()
        target = countdir / "basename"
        target.write_text('#!/bin/sh\nprintf "1\\n" >> "$STUDY_CALLS"\nexec /usr/bin/basename "$@"\n')
        target.chmod(0o755)
        bashbin = scratch / "shell"
        bashbin.mkdir()
        (bashbin / "bash").symlink_to("/bin/bash")
        # System shell first for every env/bash shebang, including Apple's Bash 3.2.
        basepath = str(bashbin) + ":/usr/bin:/bin:/usr/sbin:/sbin"
        capture = scratch / "version.bin"
        calls = scratch / "calls.txt"
        environ = dict(os.environ)
        for key in list(environ):
            if key.startswith(("_PYENV_", "PYENV_", "BASH_FUNC_")) or key in ("BASH_ENV", "ENV", "CDPATH", "GLOBIGNORE", "SHELLOPTS", "BASHOPTS"):
                environ.pop(key)
        environ.update(HOME=str(scratch), LC_ALL=locales[-1], PYENV_ROOT=str(root), PYENV_DIR=str(scratch),
                       STUDY_CAPTURE=str(capture), STUDY_CALLS=str(calls), PATH=basepath)
        hookdir = plugin / "etc" / "pyenv.d"
        real_hooks = cmd(variants["upstream"] / "bin" / "pyenv", ["hooks", "which"], environ, scratch, check=True)
        discovered = {Path(x).name for x in real_hooks.stdout.decode().splitlines()}
        expected = {p.name for p in (hookdir / "which").glob("*.bash")}
        if not expected.issubset(discovered) or not expected:
            raise AssertionError(("plugin hook discovery", discovered, expected))

        # Each tuple gives an input, expected hook value and final return code.
        cases = [
            ("installed", "3.12.5", "study-hit", [], "3.12.5", 0),
            ("nested", "3.12.5/envs/weave env", "study-hit", [], "weave env", 0),
            ("one trailing slash", "3.12.5/envs/weave env/", "study-hit", [], "weave env", 0),
            ("three trailing slashes", "3.12.5/envs/weave env///", "study-hit", [], "weave env", 0),
            ("dotted segment", "3.12.5/.", "study-hit", [], ".", 0),
            ("parent segment", "3.12.5/envs/..", "study-hit", [], "..", 0),
            ("symlink alias", "alias", "study-hit", [], "alias", 0),
            ("alias with slashes", "alias//", "study-hit", [], "alias", 0),
            ("resolved prefix", "3.11", "study-hit", [], "3.11.9", 0),
            ("missing first selection", "not-installed:3.12.5", "study-hit", [], "3.12.5", 0),
            ("dash in leaf", "-tag", "study-hit", [], "-tag", 0),
            ("literal glob", "a[1]*", "study-hit", [], "a[1]*", 0),
            ("one trailing LF", "line\n", "study-hit", [], "line", 0),
            ("two trailing LFs", "line\n\n", "study-hit", [], "line", 0),
            ("LF before slash", "line\n/", "study-hit", [], "line", 0),
            ("internal LF", "mid\nline", "study-hit", [], "mid\nline", 0),
            ("non ASCII", "café", "study-hit", [], "café", 0),
            ("backslash in leaf", "back\\slash", "study-hit", [], "back\\slash", 0),
            ("system hit", "system", "sh", [], "system", 0),
            ("failed lookup", "3.12.5", "study-no-such-command", ["--skip-advice"], "system", 127),
            ("virtualenv python-config fallback", "alias", "python3.12-config", ["--nosystem", "--skip-advice"], "alias", 0),
            ("virtualenv site-packages fallback", "alias", "study-base-only", ["--nosystem", "--skip-advice"], "alias", 0),
        ]

        def capture_case(key, version, command, flags, local_env=None):
            capture.unlink(missing_ok=True)
            calls.write_text("")
            env = dict(environ, PYENV_VERSION=version, STUDY_COMMAND=command,
                       PYENV_HOOK_PATH=str(probe), PATH=str(countdir) + ":" + basepath)
            if local_env:
                env.update(local_env)
            run = cmd(variants[key] / "bin" / "pyenv", ["which", command, *flags], env, scratch)
            trace = capture.read_bytes() if capture.exists() else None
            return (run.returncode, run.stdout, run.stderr, trace), len(calls.read_bytes().splitlines())

        def check_case(label, version, command, flags, expected_hook, code, local_env=None):
            reference, count = capture_case("upstream", version, command, flags, local_env)
            plain, _ = capture_case("plain", version, command, flags, local_env)
            normalized, _ = capture_case("normalized", version, command, flags, local_env)
            guarded, reduced = capture_case("guarded", version, command, flags, local_env)
            assert guarded == reference, (label, reference, guarded)
            if code is not None:
                hook_bytes = expected_hook.encode() + b"\0" if expected_hook is not None else None
                assert reference[0] == code and reference[3] == hook_bytes, (label, reference)
            if label == "virtualenv python-config fallback":
                assert reference[1] == os.fsencode(fallback) + b"\n", (label, reference)
            if label == "virtualenv site-packages fallback":
                assert reference[1] == os.fsencode(base / "bin" / command) + b"\n", (label, reference)
            results.append(dict(case=label, status=reference[0], hook=os.fsdecode(reference[3][:-1]) if reference[3] is not None else None,
                                plain_matches=plain == reference, normalized_matches=normalized == reference, guarded_matches=True,
                                basename_upstream=count, basename_guarded=reduced))

        for case in cases:
            check_case(*case)
        # Keep the hook search path absolute so discovery reaches basename even with a relative root.
        relative_root = scratch / "-root"
        relative_root.mkdir()
        (relative_root / "versions").symlink_to(versions, target_is_directory=True)
        check_case("relative option-like PYENV_ROOT", "3.12.5", "study-hit", [], None, None,
                   {"PYENV_ROOT": "-root", "PYENV_HOOK_PATH": str(probe) + ":" + str(hookdir)})
        # Force a system interpreter in /bin and the empty --nosystem sentinel.
        # pyenv-prefix "" then emits the filesystem root, while the command itself is missing.
        sys_python = shutil.which("python3", path="/bin")
        if sys_python:
            check_case("root from system prefix", "system", "study-no-such-command",
                       ["--nosystem", "--skip-advice"], "/", 127,
                       {"PATH": str(countdir) + ":" + str(bashbin) + ":/bin:/usr/bin"})
        for row in results:
            print(json.dumps(row, ensure_ascii=True), flush=True)
        assert {r["case"] for r in results if not r["plain_matches"]} >= {"one trailing slash", "one trailing LF"}
        normal = next(row for row in results if row["case"] == "installed")
        assert normal["basename_upstream"] - normal["basename_guarded"] == 1, normal
        if args.bats:
            for key in ("upstream", "guarded"):
                directory = variants[key]
                shutil.copytree(ROOT / "test", directory / "test", symlinks=True)
                files = [str(directory / "test" / name) for name in ("which.bats", "exec.bats")]
                process = subprocess.run([str(args.bats.resolve()), *files], cwd=directory, env=dict(os.environ, PATH=basepath), capture_output=True, text=True)
                print(key, "Bats:", process.stdout, flush=True)
                if process.returncode:
                    raise RuntimeError(process.stderr or process.stdout)

        for label, version in (("installed", "3.12.5"), ("trailing slash", "alias///")):
            env = dict(environ, PYENV_VERSION=version)
            command = ["which", "study-hit"]
            executables = {key: variants[key] / "bin" / "pyenv" for key in ("upstream", "guarded")}
            for exe in executables.values():
                cmd(exe, command, env, scratch, check=True)
            samples = {key: [] for key in executables}
            for i in range(args.pairs):
                for key in (("upstream", "guarded") if i % 2 == 0 else ("guarded", "upstream")):
                    start = time.perf_counter_ns()
                    cmd(executables[key], command, env, scratch, check=True)
                    samples[key].append((time.perf_counter_ns() - start) / 1_000_000)
            differences = [a-b for a, b in zip(samples["upstream"], samples["guarded"])]
            timings[label] = dict(median_ms={k: round(statistics.median(v), 3) for k, v in samples.items()},
                                  median_paired_saving_ms=round(statistics.median(differences), 3),
                                  pairs=args.pairs, samples_ms=samples)
            print("timing", label, timings[label]["median_ms"], "paired ms", timings[label]["median_paired_saving_ms"], flush=True)

    out = dict(platform=platform.platform(), bash=bash, core=CORE, virtualenv=PLUGIN, hooks=sorted(expected),
               operand_matrix=matrix, functional_cases=results, wall_clock=timings)
    args.out.write_text(json.dumps(out, indent=2, ensure_ascii=True) + "\n")


if __name__ == "__main__":
    main()

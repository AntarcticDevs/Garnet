from __future__ import annotations

import hashlib
import os
import platform
import subprocess
import sys
import zipfile
from pathlib import Path


def _read_requirements() -> bytes | None:
    app_path = Path(sys.argv[0])
    if zipfile.is_zipfile(app_path):
        with zipfile.ZipFile(app_path) as archive:
            try:
                return archive.read("requirements.txt")
            except KeyError:
                return None

    requirements_path = Path(__file__).with_name("requirements.txt")
    if not requirements_path.is_file():
        return None
    return requirements_path.read_bytes()


def _cache_directory() -> Path:
    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / "Garnet" / "runtime"
    elif sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "Garnet"

    xdg_cache_home = os.environ.get("XDG_CACHE_HOME")
    if xdg_cache_home:
        return Path(xdg_cache_home) / "garnet"
    return Path.home() / ".cache" / "garnet"


def _runtime_directory(requirements: bytes) -> Path:
    interpreter_identity = "\0".join(
        (
            getattr(sys, "_base_executable", None) or sys.executable,
            sys.implementation.cache_tag or "",
            sys.platform,
            platform.machine(),
        )
    ).encode("utf-8")
    fingerprint = hashlib.sha256(interpreter_identity + requirements).hexdigest()[:20]
    return _cache_directory() / fingerprint


def _venv_python(runtime_directory: Path) -> Path:
    if os.name == "nt":
        return runtime_directory / "Scripts" / "python.exe"
    return runtime_directory / "bin" / "python"


def _pip_is_available(python_executable: Path) -> bool:
    result = subprocess.run(
        [str(python_executable), "-m", "pip", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0:
        return True

    output = (result.stderr or result.stdout).strip()
    if "No module named pip" in output:
        print(
            f"pip is missing for Python at '{python_executable}'. "
            "Install pip, then run Garnet again.",
            file=sys.stderr,
        )
    else:
        print(
            f"Could not run pip for Python at '{python_executable}'.\n{output}",
            file=sys.stderr,
        )
    return False


def _requirements_hash(requirements: bytes) -> str:
    return hashlib.sha256(requirements).hexdigest()


def _environment_is_ready(
    runtime_directory: Path,
    python_executable: Path,
    requirements_hash: str,
) -> bool:
    marker = runtime_directory / ".garnet-requirements"
    return (
        python_executable.is_file()
        and marker.is_file()
        and marker.read_text(encoding="ascii").strip() == requirements_hash
    )


def _current_environment_is(runtime_directory: Path) -> bool:
    return Path(sys.prefix).resolve() == runtime_directory.resolve()


def _app_entrypoint() -> Path:
    app_path = Path(sys.argv[0]).resolve()
    if zipfile.is_zipfile(app_path):
        return app_path
    return Path(__file__).with_name("main.py").resolve()


def run() -> int:
    requirements = _read_requirements()
    if not requirements:
        print(
            "requirements.txt is missing or empty. Include it when building the .pyz.",
            file=sys.stderr,
        )
        return 1

    requirements_hash = _requirements_hash(requirements)
    runtime_directory = _runtime_directory(requirements)
    python_executable = _venv_python(runtime_directory)

    if _current_environment_is(runtime_directory):
        import main

        return 0

    if not _environment_is_ready(
        runtime_directory,
        python_executable,
        requirements_hash,
    ):
        if not _pip_is_available(Path(sys.executable)):
            return 1

        runtime_directory.parent.mkdir(parents=True, exist_ok=True)
        create_environment = subprocess.run(
            [
                sys.executable,
                "-m",
                "venv",
                "--clear",
                str(runtime_directory),
            ],
            check=False,
        )
        if create_environment.returncode != 0:
            print(
                f"Could not create the private Python environment at "
                f"'{runtime_directory}'.",
                file=sys.stderr,
            )
            return create_environment.returncode

        python_executable = _venv_python(runtime_directory)
        if not _pip_is_available(python_executable):
            return 1

        requirements_path = runtime_directory / "requirements.txt"
        requirements_path.write_bytes(requirements)
        install_dependencies = subprocess.run(
            [
                str(python_executable),
                "-m",
                "pip",
                "install",
                "--disable-pip-version-check",
                "-r",
                str(requirements_path),
            ],
            check=False,
        )
        if install_dependencies.returncode != 0:
            print(
                "Dependency installation failed. Fix the pip error and run Garnet again.",
                file=sys.stderr,
            )
            return install_dependencies.returncode

        marker = runtime_directory / ".garnet-requirements"
        marker.write_text(requirements_hash, encoding="ascii")

    return subprocess.call(
        [
            str(python_executable),
            str(_app_entrypoint()),
            *sys.argv[1:],
        ]
    )

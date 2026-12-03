import io
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import bootstrap


class BootstrapTests(unittest.TestCase):
    def test_reads_requirements_embedded_in_zipapp(self):
        requirements = b"discord.py==2.7.1\nPyYAML==6.0.4\n"
        with tempfile.TemporaryDirectory() as temporary_directory:
            archive_path = Path(temporary_directory) / "garnet.pyz"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("requirements.txt", requirements)

            with patch("bootstrap.sys.argv", [str(archive_path)]):
                self.assertEqual(bootstrap._read_requirements(), requirements)

    def test_reports_when_pip_is_missing(self):
        pip_process = subprocess.CompletedProcess(
            args=["python", "-m", "pip", "--version"],
            returncode=1,
            stdout="",
            stderr="No module named pip",
        )
        with patch("bootstrap.subprocess.run", return_value=pip_process):
            error_output = io.StringIO()
            with patch("bootstrap.sys.stderr", error_output):
                self.assertFalse(bootstrap._pip_is_available(Path("python")))

        self.assertIn("pip is missing", error_output.getvalue())

    def test_reuses_ready_environment_without_checking_pip(self):
        runtime_directory = Path("cache") / "runtime"
        python_executable = runtime_directory / "bin" / "python"
        with patch("bootstrap._read_requirements", return_value=b"dependency==1\n"):
            with patch("bootstrap._runtime_directory", return_value=runtime_directory):
                with patch("bootstrap._venv_python", return_value=python_executable):
                    with patch("bootstrap._current_environment_is", return_value=False):
                        with patch(
                            "bootstrap._environment_is_ready",
                            return_value=True,
                        ):
                            with patch("bootstrap._pip_is_available") as pip_check:
                                with patch(
                                    "bootstrap._app_entrypoint",
                                    return_value=Path("Garnet.pyz"),
                                ):
                                    with patch(
                                        "bootstrap.subprocess.call",
                                        return_value=0,
                                    ) as launch:
                                        with patch(
                                            "bootstrap.sys.argv",
                                            ["Garnet.pyz"],
                                        ):
                                            self.assertEqual(bootstrap.run(), 0)

        pip_check.assert_not_called()
        launch.assert_called_once_with(
            [str(python_executable), "Garnet.pyz"]
        )


if __name__ == "__main__":
    unittest.main()

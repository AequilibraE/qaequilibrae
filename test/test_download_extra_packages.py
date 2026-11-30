from qaequilibrae.download_extra_packages_class import DownloadAll


def _captured_command(mocker, python, uv_available):
    """Runs install_package with the subprocess call stubbed, and returns the argv it built."""
    mocker.patch(
        "qaequilibrae.download_extra_packages_class.find_spec",
        return_value=object() if uv_available else None,
    )
    mocker.patch.object(DownloadAll, "find_python", return_value=python)

    calls = []
    mocker.patch.object(DownloadAll, "execute", side_effect=lambda command: calls.append(command) or [])

    installer = DownloadAll()
    installer.install_package(installer.dependency_files[-1].read_text().strip())
    return calls[0]


def test_uv_is_pinned_to_the_interpreter_that_will_import_the_packages(mocker, tmp_path):
    """uv picks an interpreter of its own, and would otherwise fetch wheels for the wrong one.

    CI installed cp314 wheels next to a QGIS running 3.12, so every compiled AequilibraE module
    was missing as far as that interpreter was concerned.
    """
    python = str(tmp_path / "apps" / "Python312" / "python3.exe")

    command = _captured_command(mocker, python, uv_available=True)

    assert command[0] == python
    assert command[1:4] == ["-m", "uv", "pip"]
    assert "--python" in command, "uv was left to choose an interpreter on its own"
    assert command[command.index("--python") + 1] == python


def test_pip_is_not_given_the_flag(mocker, tmp_path):
    """pip always installs for the interpreter running it, and rejects the option outright."""
    python = str(tmp_path / "apps" / "Python312" / "python3.exe")

    command = _captured_command(mocker, python, uv_available=False)

    assert command[1:4] == ["-m", "pip", "install"]
    assert "--python" not in command


def test_a_python_resolved_by_name_is_left_for_uv_to_find(mocker):
    """Inside a virtual environment `find_python` returns a bare name, which would send uv looking
    down PATH again. Its own virtualenv detection is the better answer there."""
    command = _captured_command(mocker, "python3", uv_available=True)

    assert command[0] == "python3"
    assert "--python" not in command


def test_execute_closes_the_subprocess_streams(mocker):
    process = mocker.MagicMock()
    process.__enter__.return_value = process
    process.communicate.return_value = ("Installed\n", None)
    process.returncode = 0
    mocker.patch("qaequilibrae.download_extra_packages_class.subprocess.Popen", return_value=process)

    output = DownloadAll().execute(["python3", "-m", "pip", "install", "example"])

    assert output == ["python3 -m pip install example", "Installed\n"]
    process.communicate.assert_called_once_with()
    process.__exit__.assert_called_once_with(None, None, None)


def test_macos_tool_lookup_checks_uvs_default_user_install_location(mocker, tmp_path):
    uv = tmp_path / ".local" / "bin" / "uv"
    uv.parent.mkdir(parents=True)
    uv.touch()
    mocker.patch("qaequilibrae.download_extra_packages_class.shutil.which", return_value=None)
    mocker.patch("qaequilibrae.download_extra_packages_class.Path.home", return_value=tmp_path)

    assert DownloadAll._find_macos_tool("uv") == str(uv)

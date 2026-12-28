from momodesk.cli import main


def test_doctor_without_config(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert main(["doctor"]) == 0
    output = capsys.readouterr().out
    for value in ("Python 3.11.", "未连接", "真实事件尚未验证", "unknown"):
        assert value in output
    assert not list(tmp_path.iterdir())

from momodesk.cli import main


def test_doctor_without_config(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert main(["doctor"]) == 0
    output = capsys.readouterr().out
    for value in ("Python 3.11.", "未连接", "真实事件尚未验证", "unknown"):
        assert value in output
    assert not list(tmp_path.iterdir())


def test_generate_and_play_file(tmp_path, capsys):
    assert main(["scenario"]) == 0
    path = tmp_path / "scenario.jsonl"
    path.write_text(capsys.readouterr().out)
    assert main(["demo", "--replay", str(path), "--pet", "neon", "--transport", "pty"]) == 0
    output = capsys.readouterr().out
    assert output.index("电子表情") < output.index("像素橘猫")
    assert "演示模式" in output and "offline" in output and "提醒 2 次" in output
    assert main(["demo", "--replay", str(tmp_path / "missing")]) == 1
    assert "missing" not in capsys.readouterr().err

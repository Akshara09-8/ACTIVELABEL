from pathlib import Path

from experiments.check_data import main

FIXTURE = Path(__file__).parent / "fixtures" / "tiny_features.csv"


def test_cli_synthetic(capsys):
    assert main([]) == 0
    assert "synthetic" in capsys.readouterr().out


def test_cli_file(capsys):
    assert main([str(FIXTURE)]) == 0
    assert "clips:       6" in capsys.readouterr().out

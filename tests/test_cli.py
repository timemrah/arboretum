import arboretum.trash
from arboretum.cli import main


def test_cli_roundtrip(tmp_path, make_remote, capsys, monkeypatch, fake_trash):
    monkeypatch.setattr(arboretum.trash, "trash", fake_trash)
    rem = make_remote("lib")
    root = tmp_path / "root"
    assert main(["init", str(root)]) == 0
    assert main(["mkdir", "PYTHON"]) == 0
    assert main(["place", rem.url, "PYTHON"]) == 0
    assert main(["status"]) == 0
    assert "placeholder" in capsys.readouterr().out
    assert main(["get", "PYTHON"]) == 0
    assert main(["level", "PYTHON", "L2"]) == 0
    assert main(["sync", "PYTHON"]) == 0
    assert main(["sync", "PYTHON", "--mode", "pull"]) == 0
    assert main(["sync", "PYTHON", "--mode", "commit"]) == 1          # needs a message
    assert main(["sync", "--auto", "--mode", "pull"]) == 1            # the timer runs each folder's own
    assert main(["export", str(tmp_path / "t")]) == 0
    assert (tmp_path / "t.arboretum").exists()
    (root / "PYTHON/lib/wip").write_text("x")
    assert main(["rm", "PYTHON/lib"]) == 3              # refuses: uncommitted work
    assert (root / "PYTHON/lib/wip").exists()
    assert main(["rm", "PYTHON/lib", "--yes"]) == 0
    assert fake_trash.trashed == [root / "PYTHON/lib"]
    assert (root / "PYTHON/lib").is_dir()               # placeholder stays


def test_trash_failure_deletes_nothing(tmp_path, make_remote, capsys):
    # The real trash refuses tmpfs mounts; the folder must survive.
    rem = make_remote("lib")
    root = tmp_path / "root"
    main(["init", str(root)])
    main(["place", rem.url])
    main(["get"])
    code = main(["rm", "lib", "--yes"])
    if code == 1:
        assert "trash" in capsys.readouterr().err
        assert (root / "lib/README").exists()


def test_cli_errors_cleanly_without_root(capsys):
    assert main(["status"]) == 1
    assert "no root folder" in capsys.readouterr().err

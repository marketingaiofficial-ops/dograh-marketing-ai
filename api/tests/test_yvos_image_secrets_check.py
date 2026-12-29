"""The check that keeps secrets out of images built on GitHub."""

import importlib.util
import io
import json
import tarfile
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "scripts/yvos/check_no_secrets.py"
spec = importlib.util.spec_from_file_location("check_no_secrets", SCRIPT)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

# Put together here, so this file does not itself hold text shaped like a key.
FAKE_KEY = "AIza" + "a1B2c" * 7


def add(archive, name, data):
    info = tarfile.TarInfo(name)
    info.size = len(data)
    archive.addfile(info, io.BytesIO(data))


def make_image(path, layers, env=(), history=()):
    with tarfile.open(path, "w") as outer:
        names = []
        for index, files in enumerate(layers):
            buffer = io.BytesIO()
            with tarfile.open(fileobj=buffer, mode="w:gz") as layer:
                for name, data in files.items():
                    add(layer, name, data)
            names.append(f"layer{index}.tar")
            add(outer, names[-1], buffer.getvalue())
        config = {"config": {"Env": list(env)}, "history": list(history)}
        add(outer, "config.json", json.dumps(config).encode())
        manifest = [{"Config": "config.json", "Layers": names}]
        add(outer, "manifest.json", json.dumps(manifest).encode())
    return path


def test_clean_image_passes(tmp_path, capsys):
    image = make_image(
        tmp_path / "a.tar",
        [{"app/api/app.py": b"print(1)", "app/api/.env.example": b"KEY="}],
        env=["PATH=/bin", "YVOS_SECRETS_KEY="],
    )
    assert check.main(["image", str(image)]) == 0
    assert "2 files: 0 problem" in capsys.readouterr().out


@pytest.mark.parametrize(
    "name",
    [
        "app/.env",
        "app/api/.env.test",
        "app/.env.bak-20261208",
        "app/secrets/yvos-secrets.env",
        "backup/dograh-db.dump",
        "app/dump.rdb",
        "root/.docker/config.json",
        "home/dograh/id_rsa",
    ],
)
def test_forbidden_files_are_found(name):
    assert check.check_file(name, b"")


def test_key_in_an_earlier_layer_is_found_and_not_printed(tmp_path, capsys):
    image = make_image(
        tmp_path / "a.tar",
        [{"app/note.txt": f"key={FAKE_KEY}".encode()}, {"app/.wh.note.txt": b""}],
    )
    assert check.main(["image", str(image)]) == 1
    out = capsys.readouterr().out
    assert "Google API key: app/note.txt" in out
    assert FAKE_KEY not in out


def test_keys_in_image_settings_and_history_are_found(tmp_path, capsys):
    image = make_image(
        tmp_path / "a.tar",
        [{"app/a.py": b""}],
        env=["SMTP_PASSWORD=hunter2"],
        history=[{"created_by": f"ARG KEY={FAKE_KEY}"}],
    )
    assert check.main(["image", str(image)]) == 1
    out = capsys.readouterr().out
    assert "image setting SMTP_PASSWORD" in out and "image history" in out
    assert "hunter2" not in out and FAKE_KEY not in out


def test_an_empty_image_is_an_error_not_a_pass(tmp_path):
    with pytest.raises(ValueError):
        check.main(["image", str(make_image(tmp_path / "a.tar", []))])

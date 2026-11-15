from pvepilot.redact import redact_guest_config


def test_masks_secret_keys_and_password_parameters() -> None:
    config = {
        "name": "vm100",
        "cores": 2,
        "cipassword": "hunter2",
        "sshkeys": "ssh-ed25519%20AAAA",
        "mp0": "//nas/share,username=backup,password=s3cret,size=8G",
        "args": "-drive file=secret.img,password=another",
        "description": "plain text",
    }
    masked = redact_guest_config(config)
    assert masked["name"] == "vm100"
    assert masked["cores"] == 2
    assert masked["cipassword"] == "***"
    assert masked["sshkeys"] == "ssh-ed25519%20AAAA"
    assert masked["description"] == "plain text"
    assert "s3cret" not in masked["mp0"]
    assert "username=backup" in masked["mp0"]
    assert "password=***" in masked["mp0"]
    assert "another" not in masked["args"]
    assert config["cipassword"] == "hunter2"


def test_masks_nested_values() -> None:
    masked = redact_guest_config({"net0": "virtio", "meta": {"token": "abc", "note": "ok"}})
    assert masked["net0"] == "virtio"
    assert masked["meta"]["token"] == "***"
    assert masked["meta"]["note"] == "ok"

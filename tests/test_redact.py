from pvepilot.redact import redact_guest_config


def test_masks_sshkeys_and_password_keys() -> None:
    config = {
        "name": "vm100",
        "cores": 2,
        "cipassword": "hunter2",
        "SSHKeys": "ssh-ed25519%20AAAA",
        "mp0": "//nas/share,username=backup,password=s3cret",
        "description": "plain text",
    }
    masked = redact_guest_config(config)
    assert masked["name"] == "vm100"
    assert masked["cores"] == 2
    assert masked["cipassword"] == "**********"
    assert masked["SSHKeys"] == "**********"
    assert masked["description"] == "plain text"
    assert "password=s3cret" in masked["mp0"]
    assert config["cipassword"] == "hunter2"


def test_masks_nested_password_keys_only() -> None:
    masked = redact_guest_config({"net0": "virtio", "meta": {"citype": "configdrive2", "note": "ok", "password": "x"}})
    assert masked["net0"] == "virtio"
    assert masked["meta"]["citype"] == "configdrive2"
    assert masked["meta"]["note"] == "ok"
    assert masked["meta"]["password"] == "**********"

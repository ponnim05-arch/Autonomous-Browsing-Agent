import os

import pytest

import server


@pytest.mark.asyncio
async def test_nvidia_settings_update_syncs_tier_keys_and_persists_to_desktop_config(
    tmp_path, monkeypatch
):
    app_data_dir = tmp_path / "app-data"
    app_data_dir.mkdir()
    env_file = app_data_dir / ".env"
    env_file.write_text(
        "NVIDIA_API_KEY=old-shared\n"
        "NVIDIA_FAST_API_KEY=old-fast\n"
        "NVIDIA_REASONING_API_KEY=old-reasoning\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("APP_DATA_DIR", str(app_data_dir))
    monkeypatch.setenv("NVIDIA_API_KEY", "old-shared")
    monkeypatch.setenv("NVIDIA_FAST_API_KEY", "old-fast")
    monkeypatch.setenv("NVIDIA_REASONING_API_KEY", "old-reasoning")

    result = await server.update_api_keys(
        server.ApiKeysUpdate(nvidia_api_key="new-shared")
    )

    assert result == {"status": "saved", "updated": ["nvidia_api_key"]}
    assert os.environ["NVIDIA_API_KEY"] == "new-shared"
    assert os.environ["NVIDIA_FAST_API_KEY"] == "new-shared"
    assert os.environ["NVIDIA_REASONING_API_KEY"] == "new-shared"
    assert env_file.read_text(encoding="utf-8").splitlines() == [
        "NVIDIA_API_KEY=new-shared",
        "NVIDIA_FAST_API_KEY=new-shared",
        "NVIDIA_REASONING_API_KEY=new-shared",
    ]

"""What a public server must refuse, and that it says why without repeating secrets."""

import os
import subprocess
import sys

import pytest
from pydantic import ValidationError

from app.core.config import ConfigurationError, Settings, get_settings

PASSWORD = "correct-horse-battery-staple"  # noqa: S105
SAFE = {
    "environment": "production",
    "allowed_origins": ["https://roadlens.example"],
    "live_time_limit_s": 600,
    "max_sessions_per_visitor": 1,
    "source_url": "https://example.org/roadlens",
    "host_notice": "An example host.",
    "commit": "a" * 40,
    "database_url": f"postgresql://roadlens:{PASSWORD}@db/roadlens",
}


def make(**changes):
    return Settings(_env_file=None, **{**SAFE, **changes})


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in list(os.environ):
        if name.startswith("ROADLENS_"):
            monkeypatch.delenv(name)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_safe_settings_are_accepted_and_development_tools_are_off():
    settings = make()
    assert settings.image_endpoint is False
    assert settings.recorded_model == "yolo26n-v8.4.0"


@pytest.mark.parametrize(
    ("changes", "names"),
    [
        ({"model": "roadlens7s-1.0"}, "ROADLENS_ALLOW_UNAPPROVED_MODEL"),
        ({"model": "roadlens7s-1.0", "allow_unapproved_model": True}, "has not passed"),
        ({"allow_unapproved_model": True}, "ROADLENS_ALLOW_UNAPPROVED_MODEL"),
        ({"weights_path": "own.pt"}, "ROADLENS_WEIGHTS_PATH"),
        ({"weights_sha256": "0" * 64}, "ROADLENS_WEIGHTS_PATH"),
        ({"vehicle_classes": {"truck": "van"}}, "ROADLENS_VEHICLE_CLASSES"),
        ({"vehicle_classes": {"person": "car"}}, "ROADLENS_VEHICLE_CLASSES"),
        ({"image_endpoint": True}, "ROADLENS_IMAGE_ENDPOINT"),
        ({"log_json": False}, "ROADLENS_LOG_JSON"),
        ({"log_level": "DEBUG"}, "ROADLENS_LOG_LEVEL"),
        ({"allowed_origins": []}, "ROADLENS_ALLOWED_ORIGINS"),
        ({"allowed_origins": ["*"]}, "ROADLENS_ALLOWED_ORIGINS"),
        ({"allowed_origins": ["https://*.example"]}, "ROADLENS_ALLOWED_ORIGINS"),
        ({"allowed_origins": ["http://roadlens.example"]}, "must use https"),
        ({"allowed_origins": ["http://localhost:8080"]}, "must use https"),
        ({"allowed_origins": ["https://roadlens.example/"]}, "must be exact"),
        ({"trusted_proxies": ["*"]}, "ROADLENS_TRUSTED_PROXIES"),
        ({"trusted_proxies": ["0.0.0.0/0"]}, "ROADLENS_TRUSTED_PROXIES"),
        ({"database_url": "postgresql://roadlens@db/roadlens"}, "ROADLENS_DATABASE_URL"),
        ({"database_url": "postgresql://roadlens:short@db/roadlens"}, "ROADLENS_DATABASE_URL"),
        ({"metrics_token": "short"}, "ROADLENS_METRICS_TOKEN"),
        ({"live_time_limit_s": 0}, "ROADLENS_LIVE_TIME_LIMIT_S"),
        ({"max_sessions_per_visitor": 0}, "ROADLENS_MAX_SESSIONS_PER_VISITOR"),
        ({"commit": ""}, "ROADLENS_COMMIT"),
        ({"source_url": ""}, "ROADLENS_SOURCE_URL"),
        ({"host_notice": " "}, "ROADLENS_HOST_NOTICE"),
    ],
)
def test_unsafe_settings_are_refused(changes, names):
    with pytest.raises(ValidationError, match=names):
        make(**changes)


def test_testing_differs_only_in_local_addresses_and_the_source_link():
    local = {"environment": "testing", "commit": "", "source_url": "", "host_notice": ""}
    make(**local, allowed_origins=["http://localhost:8080"])
    with pytest.raises(ValidationError, match="must use https"):
        make(**local, allowed_origins=["http://roadlens.example"])
    with pytest.raises(ValidationError, match="has not passed"):
        make(**local, model="roadlens7n-1.0", allow_unapproved_model=True)


def test_leaving_classes_out_is_allowed():
    assert set(make(vehicle_classes={"car": "car"}).vehicle_classes) == {"car"}


def test_misspelt_variables_are_refused(monkeypatch):
    monkeypatch.setenv("ROADLENS_MAX_LIVE_SESSION", "1")
    with pytest.raises(ValidationError, match="ROADLENS_MAX_LIVE_SESSION: unknown"):
        make()


def test_the_password_can_come_from_a_file(tmp_path):
    file = tmp_path / "password"
    file.write_text("p@ss/word:with-symbols\n")
    settings = make(
        database_url="postgresql://roadlens@db:5432/roadlens", database_password_file=file
    )
    assert settings.connection_url == (
        "postgresql://roadlens:p%40ss%2Fword%3Awith-symbols@db:5432/roadlens"
    )
    with pytest.raises(ValidationError, match="ROADLENS_DATABASE_PASSWORD_FILE"):
        make(database_url="postgresql://roadlens@db/x", database_password_file=tmp_path / "none")


def test_errors_never_repeat_values(monkeypatch):
    monkeypatch.setenv("ROADLENS_DATABASE_URL", f"postgresql://u:{PASSWORD}@db/x")
    monkeypatch.setenv("ROADLENS_PORT", "not-a-port-9137")
    with pytest.raises(ConfigurationError) as caught:
        get_settings()
    assert "ROADLENS_PORT" in str(caught.value)
    assert PASSWORD not in str(caught.value)
    assert "9137" not in str(caught.value)


def test_the_real_command_does_not_start():
    environment = {
        **os.environ,
        "ROADLENS_ENVIRONMENT": "production",
        "ROADLENS_MODEL": "roadlens7s-1.0",
        "ROADLENS_ALLOW_UNAPPROVED_MODEL": "true",
        "ROADLENS_DATABASE_URL": f"postgresql://u:{PASSWORD}@db/x",
    }
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "app"], env=environment, capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 1
    assert "roadlens7s-1.0 has not passed its evaluation" in done.stderr
    assert "ROADLENS_ALLOWED_ORIGINS: must use https" in done.stderr
    assert "Traceback" not in done.stderr
    assert PASSWORD not in done.stderr + done.stdout

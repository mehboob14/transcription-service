import pytest

from app import audio
from app.errors import AppError


@pytest.mark.parametrize(
    "name,fmt",
    [
        ("tone.mp3", "mp3"),
        ("tone.wav", "wav"),
        ("tone.m4a", "m4a"),
        ("tone.flac", "flac"),
        ("tone.ogg", "ogg"),
        ("tone.webm", "webm"),
        ("tone_audio.mp4", "m4a"),
        ("silence.wav", "wav"),
    ],
)
def test_supported_formats(audio_files, settings, name, fmt):
    meta = audio.probe(audio_files[name], settings)
    assert meta["format"] == fmt
    assert 1.5 < meta["duration_seconds"] < 2.5
    assert meta["size_bytes"] == audio_files[name].stat().st_size
    assert meta["sample_rate"] and meta["channels"]


@pytest.mark.parametrize(
    "name,code",
    [
        ("empty.wav", "EMPTY_FILE"),
        ("corrupt.mp3", "CORRUPT_AUDIO"),
        ("video_only.mp4", "NO_AUDIO_STREAM"),
        ("archive.mp3", "UNSUPPORTED_FORMAT"),
        ("playlist.mp3", "UNSUPPORTED_FORMAT"),
        ("concat.mp3", "UNSUPPORTED_FORMAT"),
        ("image.wav", "UNSUPPORTED_FORMAT"),
        ("document.mp3", "UNSUPPORTED_FORMAT"),
    ],
)
def test_rejected_files(audio_files, settings, name, code):
    with pytest.raises(AppError) as e:
        audio.probe(audio_files[name], settings)
    assert e.value.code.value == code


def test_lying_header_reports_short_duration(audio_files, settings):
    # The pipeline (group 5) re-measures real duration; probe trusts the header.
    assert audio.probe(audio_files["lying_header.wav"], settings)["duration_seconds"] < 0.1


def test_probe_never_uses_a_shell_or_network(monkeypatch, audio_files, settings):
    seen = {}
    real = audio.subprocess.run

    def spy(cmd, **kw):
        seen["cmd"], seen["kw"] = cmd, kw
        return real(cmd, **kw)

    monkeypatch.setattr(audio.subprocess, "run", spy)
    audio.probe(audio_files["tone.wav"], settings)
    assert isinstance(seen["cmd"], list) and not seen["kw"].get("shell")
    assert seen["cmd"][seen["cmd"].index("-protocol_whitelist") + 1] == "file"
    assert seen["kw"]["stdin"] is audio.subprocess.DEVNULL and seen["kw"]["timeout"] == 15

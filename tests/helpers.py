META = {
    "size_bytes": 1000,
    "format": "wav",
    "codec": "pcm_s16le",
    "duration_seconds": 12.5,
    "sample_rate": 44100,
    "channels": 2,
    "bit_rate": None,
}


def make_job(app, **kw):
    from app import jobs

    with app.state.session_factory() as s:
        return jobs.create_job(
            s,
            filename=kw.pop("filename", "a.wav"),
            audio_metadata=kw.pop("audio_metadata", META),
            **kw,
        )

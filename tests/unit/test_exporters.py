import json

import srt
import webvtt

from app import exporters as ex

T = {
    "text": "Hello world. Second line.",
    "language": "en",
    "model": "m",
    "duration": 3730.0,
    "no_speech": False,
    "segments": [
        {"id": 0, "start": 3725.5, "end": 3727.25, "text": "Hello <b>world</b> & co --> x"},
        {"id": 1, "start": 3728.0, "end": 3729.0, "text": "Second\n\nline."},
    ],
    "words": None,
}


def test_timestamp_formatting():
    assert ex.timestamp(3725.5, ",") == "01:02:05,500"
    assert ex.timestamp(3727.25, ".") == "01:02:07.250"
    assert ex.timestamp(0, ",") == "00:00:00,000"
    assert ex.timestamp(359999.9995, ",").startswith("100:")  # no overflow crash


def test_srt_parses_and_times():
    cues = list(srt.parse(ex.to_srt(T)))
    assert len(cues) == 2 and cues[0].index == 1
    assert "01:02:05,500 --> 01:02:07,250" in ex.to_srt(T)
    assert "-->" not in cues[0].content and "\n\n" not in cues[1].content


def test_vtt_parses_and_times():
    out = ex.to_vtt(T)
    assert out.startswith("WEBVTT\n\n") and "01:02:05.500 --> 01:02:07.250" in out
    assert "&lt;b>" in out and "&amp;" in out
    caps = webvtt.from_string(out).captions
    assert len(caps) == 2 and caps[0].start == "01:02:05.500"


def test_txt_paragraphs_and_empty():
    assert ex.to_txt(T).split("\n\n")[0].startswith("Hello")
    assert ex.to_txt({"segments": []}) == ""
    assert ex.to_srt({"segments": []}) == ""


def test_json_contains_metadata():
    d = json.loads(ex.to_json(T, "id1", {"format": "mp3"}))
    assert d["job_id"] == "id1" and d["metadata"] == {"format": "mp3"} and d["segments"]


def test_download_name_and_disposition():
    assert ex.download_name("interview.mp3", "srt") == "interview.srt"
    assert ex.download_name("a.b.wav", "txt") == "a.b.txt"
    h = ex.content_disposition('x"\r\nSet-Cookie: a=b.srt')
    assert "\r" not in h and "\n" not in h and 'filename="x__' in h
    assert "filename*=UTF-8''" in ex.content_disposition("réunion.srt")

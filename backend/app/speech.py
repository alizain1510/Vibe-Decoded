"""Speech adapter (stub). Text-to-speech is not enabled in this build.

The interface exists so a speech service can be added without touching any caller. To read
explanations aloud with Amazon Polly, implement `PollySpeech.synthesize` with
`boto3.client("polly").synthesize_speech(Text=text, OutputFormat="mp3", VoiceId=...)`,
return the audio bytes, and have `get_speech()` return it. Callers already treat `None` as
"speech unavailable", so the app keeps working when the service is off or fails.
"""

from __future__ import annotations

from typing import Protocol


class SpeechProvider(Protocol):
    def synthesize(self, text: str, language: str) -> bytes | None:
        """Audio for the text (for example MP3), or None when speech is unavailable."""
        ...


class DisabledSpeech:
    def synthesize(self, text: str, language: str) -> bytes | None:
        return None


def get_speech() -> SpeechProvider:
    return DisabledSpeech()

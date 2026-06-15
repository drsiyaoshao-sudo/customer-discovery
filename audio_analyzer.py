"""
Analyze a call recording to detect interviewer enthusiasm.
All ML imports are lazy — missing deps degrade gracefully.
"""
from __future__ import annotations

import logging
import os
import tempfile

logger = logging.getLogger(__name__)

# Model is loaded once at first use and reused for all subsequent calls.
# Re-instantiating AutoModel on every call spawns new multiprocessing workers
# that conflict with the previous run's teardown and cause hangs.
_funasr_model = None


def _get_funasr_model():
    global _funasr_model
    if _funasr_model is None:
        from funasr import AutoModel
        _funasr_model = AutoModel(
            model="iic/SenseVoiceSmall",
            vad_model="fsmn-vad",
            disable_update=True,
            device="cpu",
        )
        logger.info("[audio] FunASR model loaded and cached")
    return _funasr_model


def _transcribe(audio_path: str) -> tuple[str, float]:
    """Returns (transcript_text, duration_seconds). Tries FunASR first, falls back to Whisper."""
    try:
        return _transcribe_funasr(audio_path)
    except Exception as e:
        logger.warning(f"[audio] FunASR failed ({type(e).__name__}: {e}), falling back to Whisper")
        return _transcribe_whisper(audio_path)


def _transcribe_funasr(audio_path: str) -> tuple[str, float]:
    """FunASR transcription using SenseVoiceSmall (170x realtime on GPU, 17x on CPU)."""
    import re
    model = _get_funasr_model()
    result = model.generate(input=audio_path, batch_size_s=300, language="en")
    if not result:
        raise ValueError("FunASR returned empty result")
    # VAD splits audio into multiple segments; collect all text and find max end time
    texts = []
    last_end_ms = 0.0
    for seg in result:
        raw = seg.get("text", "")
        clean = re.sub(r"<\|[^|]+\|>", "", raw).strip()
        if clean:
            texts.append(clean)
        for ts in (seg.get("timestamp") or []):
            if ts and len(ts) >= 2:
                last_end_ms = max(last_end_ms, ts[1])
    text = " ".join(texts)
    # Fall back to ffprobe when FunASR doesn't emit timestamps (e.g. VAD+SenseVoice mode)
    if last_end_ms == 0.0:
        import subprocess
        r = subprocess.run(
            ["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
             "-of", "csv=p=0", audio_path],
            capture_output=True, text=True,
        )
        try:
            last_end_ms = float(r.stdout.strip()) * 1000
        except ValueError:
            pass
    return text, last_end_ms / 1000.0


def _transcribe_whisper(audio_path: str) -> tuple[str, float]:
    """Whisper fallback transcription."""
    import whisper
    model = whisper.load_model("base")
    result = model.transcribe(audio_path)
    segs = result.get("segments") or []
    duration = segs[-1]["end"] if segs else 0.0
    return result["text"].strip(), duration


def _vader_signal(text: str) -> tuple[int, float]:
    """Returns (signal 1-3, compound_score)."""
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
    compound = SentimentIntensityAnalyzer().polarity_scores(text)["compound"]
    if compound < 0.1:
        signal = 1
    elif compound < 0.35:
        signal = 2
    else:
        signal = 3
    return signal, compound


def _load_audio(audio_path: str):
    """Load audio with librosa, converting via pydub if needed for m4a/aac."""
    import librosa
    try:
        return librosa.load(audio_path, sr=None, mono=True)
    except Exception:
        from pydub import AudioSegment
        seg = AudioSegment.from_file(audio_path)
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        wav_path = tmp.name
        tmp.close()
        try:
            seg.export(wav_path, format="wav")
            return librosa.load(wav_path, sr=None, mono=True)
        finally:
            try:
                os.unlink(wav_path)
            except OSError:
                pass


def _acoustic_signal(audio_path: str, duration: float, word_count: int) -> tuple[int, float, float]:
    """Returns (signal 1-3, pitch_std_hz, speaking_rate_wps)."""
    import numpy as np
    y, sr = _load_audio(audio_path)
    f0 = __import__("librosa").yin(y, fmin=75, fmax=600, sr=sr)
    nonzero = f0[f0 > 0]
    pitch_std = float(np.std(nonzero)) if len(nonzero) > 10 else 0.0
    rate = word_count / duration if duration > 0 else 0.0
    if pitch_std < 30 and rate < 2.5:
        signal = 1
    elif pitch_std > 60 or rate > 3.5:
        signal = 3
    else:
        signal = 2
    return signal, pitch_std, rate


def analyze_recording(audio_path: str) -> dict:
    """
    Transcribe and analyze a call recording for interviewer enthusiasm.

    Returns dict with: transcript, duration_seconds, word_count, vader_compound,
    pitch_std_hz, speaking_rate_wps, suggested_enthusiasm (1-3), analysis_notes.
    """
    transcript, duration = _transcribe(audio_path)
    word_count = len(transcript.split())

    text_signal, vader_compound = _vader_signal(transcript)

    pitch_std_hz = 0.0
    speaking_rate_wps = word_count / duration if duration > 0 else 0.0
    acoustic_signal = None
    acoustic_note = ""

    try:
        acoustic_signal, pitch_std_hz, speaking_rate_wps = _acoustic_signal(
            audio_path, duration, word_count
        )
    except Exception as e:
        logger.warning(f"[audio] Acoustic analysis failed ({type(e).__name__}): {e}")
        acoustic_note = f"Acoustic analysis unavailable ({type(e).__name__}). "

    if acoustic_signal is not None:
        suggested = max(1, min(3, round((text_signal + acoustic_signal) / 2)))
    else:
        suggested = text_signal

    labels = {1: "Skeptical/neutral", 2: "Moderate", 3: "Bullish/enthusiastic"}
    notes = (
        f"Duration: {duration:.0f}s, {word_count} words ({speaking_rate_wps:.1f} wps). "
        f"Text sentiment (VADER {vader_compound:+.2f}) → signal {text_signal}. "
        + (f"Pitch std {pitch_std_hz:.1f} Hz → acoustic signal {acoustic_signal}. " if acoustic_signal else "")
        + acoustic_note
        + f"Combined: {suggested} ({labels[suggested]})."
    )

    return {
        "transcript": transcript,
        "duration_seconds": round(duration, 2),
        "word_count": word_count,
        "vader_compound": round(vader_compound, 4),
        "pitch_std_hz": round(pitch_std_hz, 2),
        "speaking_rate_wps": round(speaking_rate_wps, 2),
        "suggested_enthusiasm": suggested,
        "analysis_notes": notes,
    }

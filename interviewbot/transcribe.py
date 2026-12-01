"""Local voice-note transcription with faster-whisper (lazy-loaded)."""
from __future__ import annotations

_model = None


def transcribe(path: str, model_size: str = "small", compute_type: str = "int8", device: str = "cpu") -> str:
    global _model
    if _model is None:
        from faster_whisper import WhisperModel  # imported lazily: heavy

        _model = WhisperModel(model_size, device=device, compute_type=compute_type)
    segments, _info = _model.transcribe(path, vad_filter=True, beam_size=1)
    return " ".join(s.text.strip() for s in segments).strip()

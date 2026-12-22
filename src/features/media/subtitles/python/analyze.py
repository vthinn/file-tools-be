"""Read files prepared by the worker and emit bounded JSON to stdout."""
import json
import math
import os
import sys


def identify(path):
    from lingua import LanguageDetectorBuilder

    with open(path, encoding="utf-8") as stream:
        sample = stream.read(16_000)
    if sum(c.isalpha() for c in sample) < 20:
        return None
    detector = LanguageDetectorBuilder.from_all_languages().with_low_accuracy_mode().build()
    values = detector.compute_language_confidence_values(sample)
    if len(values) < 2 or values[0].value < 0.55 or values[0].value - values[1].value < 0.22:
        return None
    return values[0].language.iso_code_639_1.name.lower()


def likely_singing(audio, vocal_fraction):
    import numpy as np

    # Singing with accompaniment tends to remain audible between detected vocal phrases.
    minimum_samples = 5 * 16000
    frame_size = 1600
    if len(audio) < minimum_samples or not 0.12 <= vocal_fraction <= 0.72:
        return False
    frames = audio[:len(audio) // frame_size * frame_size].reshape(-1, frame_size)
    levels = np.sqrt(np.mean(frames ** 2, axis=1))
    def sustained(window):
        active_level = np.percentile(window, 95)
        return active_level >= 0.01 and np.mean(window >= active_level * 0.18) >= 0.90

    if sustained(levels):
        return True
    sustained_frames = 0
    frames_per_window = 300
    for start in range(0, len(levels), frames_per_window):
        window = levels[start:start + frames_per_window]
        if len(window) < 50:
            continue
        if sustained(window):
            sustained_frames += len(window)
    return sustained_frames >= 0.60 * len(levels)


def transcribe(path, mode="auto", source_language=None):
    from faster_whisper import WhisperModel
    from faster_whisper.audio import decode_audio
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    audio = decode_audio(path)
    vad = VadOptions(min_silence_duration_ms=500, speech_pad_ms=0)
    timestamps = get_speech_timestamps(audio, vad) if len(audio) else []
    vocal_fraction = sum(item["end"] - item["start"] for item in timestamps) / max(1, len(audio))
    music = mode == "music" or likely_singing(audio, vocal_fraction)

    model_dir = os.environ.get("SUBTITLE_STT_MODEL")
    if not model_dir or not os.path.isdir(model_dir):
        raise RuntimeError("Local model directory is missing")
    if getattr(os, "cpu_count", None):
        threads = min(4, os.cpu_count() or 2)
    else:
        threads = 2
    model = WhisperModel(model_dir, device="cpu", compute_type="int8", cpu_threads=threads,
                         num_workers=1, local_files_only=True)
    language = source_language
    if music and not language and timestamps:
        import numpy as np

        vocal_sample = np.concatenate([audio[item["start"]:item["end"]] for item in timestamps])[:60 * 16000]
        detected, probability, _ = model.detect_language(audio=vocal_sample, language_detection_segments=2)
        if probability >= 0.60:
            language = detected
    segments, info = model.transcribe(audio, task="transcribe", beam_size=3, vad_filter=not music,
                                      language=language, language_detection_segments=3,
                                      condition_on_previous_text=False)
    output = []
    for segment in segments:
        if not math.isfinite(segment.start + segment.end):
            continue
        if segment.no_speech_prob >= 0.6 and (not music or segment.avg_logprob < -0.65):
            continue
        if segment.avg_logprob < -1.2 or not segment.text.strip():
            continue
        output.append({"startMs": round(segment.start * 1000),
                       "endMs": round(segment.end * 1000), "text": segment.text.strip()})
    return {"language": info.language if info.language_probability >= 0.60 else None, "segments": output, "audioMode": "lyrics" if music else "speech"}


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "identify":
        result = identify(sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == "transcribe":
        result = transcribe(sys.argv[2])
    elif len(sys.argv) == 5 and sys.argv[1] == "transcribe" and sys.argv[3] in {"auto", "music"} and sys.argv[4] in {"auto", "vi", "en", "ja", "other"}:
        result = transcribe(sys.argv[2], sys.argv[3], None if sys.argv[4] in {"auto", "other"} else sys.argv[4])
    else:
        raise SystemExit(2)
    print(json.dumps(result, ensure_ascii=False))

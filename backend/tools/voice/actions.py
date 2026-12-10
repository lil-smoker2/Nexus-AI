"""Aura voice abilities — fully local, no API keys.

TTS: Piper neural TTS (primary, realistic female voice) with espeak-ng fallback.
STT: Whisper tiny (primary, offline) or Vosk (fallback) — records microphone and returns text.

Both degrade gracefully if the underlying tool/model is missing.
"""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import tempfile
import wave
import json
import numpy as np
from typing import Any, Dict, Optional

MODEL_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "models"))
MODEL_DIR = os.path.join(MODEL_ROOT, "vosk-model-small-en-us-0.15")
WHISPER_MODEL_DIR = os.path.join(MODEL_ROOT, "whisper-tiny")
PIPER_MODEL_DIR = os.path.join(MODEL_ROOT, "piper")

# ---------------------------------------------------------------------------
# Text-to-speech (Piper neural TTS, with espeak-ng fallback)
# ---------------------------------------------------------------------------

_piper_voice = None


def _load_piper():
    """Load a Piper voice model from backend/models/piper/.

    Looks for any .onnx file in the directory. Returns (PiperVoice, model_path).
    """
    global _piper_voice
    if _piper_voice is not None:
        return _piper_voice

    try:
        from piper import PiperVoice
    except Exception as e:
        raise RuntimeError(f"piper-tts not installed: {e}")

    if not os.path.isdir(PIPER_MODEL_DIR):
        raise RuntimeError(
            f"Piper model directory not found at {PIPER_MODEL_DIR}. "
            "Download a Piper .onnx voice model into backend/models/piper/"
        )

    onnx_files = [f for f in os.listdir(PIPER_MODEL_DIR) if f.endswith(".onnx")]
    if not onnx_files:
        raise RuntimeError(
            f"No Piper .onnx model found in {PIPER_MODEL_DIR}. "
            "Download a Piper voice model (e.g. from rhasspy/piper-voices)."
        )

    model_path = os.path.join(PIPER_MODEL_DIR, sorted(onnx_files)[0])
    _piper_voice = PiperVoice.load(model_path)
    return _piper_voice


def piper_tts(text: str) -> Dict[str, Any]:
    """Synthesize text to speech using Piper neural TTS.

    Returns {ok, error?, wav_bytes?} — WAV audio as raw bytes for the client
    to play back in the browser.
    """
    if not text or not text.strip():
        return {"ok": False, "error": "piper tts: empty text"}

    try:
        voice = _load_piper()
    except Exception as e:
        return {"ok": False, "error": str(e)}

    try:
        import io
        import wave as _wave

        buf = io.BytesIO()
        with _wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)  # 16-bit PCM
            wf.setframerate(voice.config.sample_rate)

            for audio_chunk in voice.synthesize(text):
                wf.writeframes(audio_chunk.audio_int16_bytes)

        wav_bytes = buf.getvalue()
        return {"ok": True, "wav_bytes": wav_bytes, "engine": "piper"}
    except Exception as e:
        return {"ok": False, "error": f"piper tts failed: {e}"}


def espeak_tts_wav(text: str, voice: str = "en", speed: int = 160) -> Dict[str, Any]:
    """Synthesize text to WAV using espeak-ng (fallback)."""
    try:
        import subprocess as _sub
        import tempfile as _tf
        tmp = _tf.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp.close()
        try:
            _sub.run(
                ["espeak-ng", "-v", voice, "-s", str(speed), "-w", tmp.name, text],
                check=True, capture_output=True,
            )
            with open(tmp.name, "rb") as f:
                wav_bytes = f.read()
            return {"ok": True, "wav_bytes": wav_bytes, "engine": "espeak-ng"}
        finally:
            try:
                os.unlink(tmp.name)
            except Exception:
                pass
    except FileNotFoundError:
        return {"ok": False, "error": "espeak-ng not installed"}
    except Exception as e:
        return {"ok": False, "error": f"espeak-ng failed: {e}"}


def tts(text: str, voice: str = "en", speed: int = 160) -> Dict[str, Any]:
    """Synthesize text to WAV audio bytes using Piper, falling back to espeak-ng.

    Returns {ok, error?, wav_bytes?, engine?}.
    """
    if not text or not text.strip():
        return {"ok": False, "error": "tts: empty text"}

    # Try Piper first (neural, high quality, realistic female voice)
    result = piper_tts(text)
    if result.get("ok"):
        return result

    # Fall back to espeak-ng
    return espeak_tts_wav(text, voice=voice, speed=speed)


# ---------------------------------------------------------------------------
# Speech-to-text (Vosk offline)
# ---------------------------------------------------------------------------

_vosk_model = None


def _load_vosk():
    global _vosk_model
    if _vosk_model is not None:
        return _vosk_model
    try:
        from vosk import Model, KaldiRecognizer
    except Exception as e:
        raise RuntimeError(f"vosk not installed: {e}")
    if not os.path.isdir(MODEL_DIR):
        raise RuntimeError(
            f"Vosk model not found at {MODEL_DIR}. "
            "Download vosk-model-small-en-us-0.15 into backend/models/"
        )
    _vosk_model = (Model(MODEL_DIR), KaldiRecognizer)
    return _vosk_model


def _default_source() -> Optional[str]:
    """Return the current PulseAudio/PipeWire default source name, if any."""
    try:
        out = subprocess.run(
            ["pactl", "get-default-source"],
            capture_output=True, text=True, timeout=5,
        )
        name = (out.stdout or "").strip()
        return name or None
    except Exception:
        return None


def _first_microphone_source() -> Optional[str]:
    """Return the first non-monitor (real microphone) source name, if any."""
    try:
        out = subprocess.run(
            ["pactl", "list", "short", "sources"],
            capture_output=True, text=True, timeout=5,
        )
        for line in (out.stdout or "").splitlines():
            parts = line.split("\t")
            if len(parts) >= 2:
                name = parts[1].strip()
                if name and ".monitor" not in name:
                    return name
    except Exception:
        pass
    return None


def _pick_capture_source() -> Optional[str]:
    """Choose a real microphone source, avoiding monitor (loopback) sources.

    Recording from a monitor source captures system audio (usually silence when
    nothing is playing), which is the common cause of "no speech detected".
    """
    src = _default_source()
    if src and ".monitor" not in src:
        return src
    mic = _first_microphone_source()
    if mic:
        return mic
    return src


def stt(duration: int = 5, sample_rate: int = 16000) -> Dict[str, Any]:
    """Record `duration` seconds from the default mic and transcribe offline.

    Captures raw PCM from a real microphone source (parecord, falling back to
    arecord), then decodes with Whisper tiny (primary) or Vosk (fallback).
    Returns {ok, text, error?}.
    """
    # Whisper tiny first; fall back to Vosk only when Whisper is unavailable.
    try:
        whisper_result = whisper_stt(duration=duration, sample_rate=sample_rate)
    except Exception as e:
        whisper_result = {"ok": False, "error": str(e), "whisper_unavailable": True}
    if whisper_result.get("ok") or not whisper_result.get("whisper_unavailable"):
        return whisper_result

    # Fall back to Vosk
    try:
        model, RecognizerCls = _load_vosk()
    except Exception as e:
        return {"ok": False, "error": str(e)}

    source = _pick_capture_source()

    if shutil.which("parecord") is None and shutil.which("arecord") is None:
        return {"ok": False, "error": "no recording tool (install pulseaudio-utils or alsa-utils)"}

    # Record directly to a WAV file. Writing to a pipe and then killing the
    # recorder loses buffered audio, so we capture to a file and finalize it
    # with SIGINT. The first capture after the device has been idle/suspended
    # often returns silence while the audio graph warms up, so retry once.
    tmp_wav = None
    last_err = None
    for _attempt in range(2):
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp.close()
        try:
            if shutil.which("parecord"):
                rec_cmd = [
                    "parecord",
                    "--file-format=wav",
                    "--format=s16le",
                    "--rate=%d" % sample_rate,
                    "--channels=1",
                ]
                if source:
                    rec_cmd.append("--device=%s" % source)
                rec_cmd.append(tmp.name)
            else:
                rec_cmd = [
                    "arecord", "-q", "-t", "wav",
                    "-f", "S16_LE", "-r", str(sample_rate), "-c", "1",
                ]
                if source:
                    rec_cmd += ["-D", source]
                rec_cmd.append(tmp.name)

            try:
                proc = subprocess.Popen(rec_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            except FileNotFoundError:
                return {"ok": False, "error": "recording tool not found (install pulseaudio-utils or alsa-utils)"}

            try:
                proc.wait(timeout=duration)
            except subprocess.TimeoutExpired:
                # Graceful stop so the recorder finalizes the WAV header.
                try:
                    proc.send_signal(signal.SIGINT)
                except Exception:
                    pass
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        except Exception as e:
            last_err = f"recording error: {e}"
            try:
                os.unlink(tmp.name)
            except Exception:
                pass
            continue

        size = os.path.getsize(tmp.name) if os.path.exists(tmp.name) else 0
        if size > 44:  # more than a bare WAV header => real audio captured
            tmp_wav = tmp.name
            break
        # Empty capture; clean up and retry (device may need to warm up).
        try:
            os.unlink(tmp.name)
        except Exception:
            pass

    if tmp_wav is None:
        return {
            "ok": False,
            "error": last_err or "microphone produced no audio (check mic is connected and not muted)",
            "source": source,
        }

    # Transcribe with Vosk.
    try:
        import wave as _wave

        wf = _wave.open(tmp_wav, "rb")
        rec = RecognizerCls(model, wf.getframerate())
        rec.SetWords(True)
        result_text = ""
        while True:
            data = wf.readframes(4000)
            if len(data) == 0:
                break
            if rec.AcceptWaveform(data):
                part = json.loads(rec.Result())
                result_text += " " + part.get("text", "")
        part = json.loads(rec.FinalResult())
        result_text += " " + part.get("text", "")
        wf.close()
    except Exception as e:
        return {"ok": False, "error": f"transcription failed: {e}"}
    finally:
        try:
            os.unlink(tmp_wav)
        except Exception:
            pass

    text = result_text.strip()
    if text:
        return {"ok": True, "text": text}
    return {
        "ok": False,
        "error": "no speech detected (captured audio but heard nothing; check the microphone is not muted and speak clearly)",
        "source": source,
        "duration": duration,
    }


# ---------------------------------------------------------------------------
# Speech-to-text (OpenAI Whisper tiny — local HF format)
# ---------------------------------------------------------------------------

_whisper_processor = None
_whisper_model = None


def _load_whisper():
    global _whisper_processor, _whisper_model
    if _whisper_processor is not None:
        return _whisper_processor, _whisper_model
    try:
        from transformers import WhisperProcessor, WhisperForConditionalGeneration
        import torch
    except Exception as e:
        raise RuntimeError(f"transformers/torch not installed: {e}")
    if not os.path.isdir(WHISPER_MODEL_DIR):
        raise RuntimeError(
            f"Whisper model not found at {WHISPER_MODEL_DIR}. "
            "Place whisper-tiny files into backend/models/whisper-tiny/"
        )
    _whisper_processor = WhisperProcessor.from_pretrained(WHISPER_MODEL_DIR)
    _whisper_model = WhisperForConditionalGeneration.from_pretrained(WHISPER_MODEL_DIR)
    _whisper_model.eval()
    return _whisper_processor, _whisper_model


def _resample_audio(audio: np.ndarray, orig_sr: int, target_sr: int = 16000) -> np.ndarray:
    if orig_sr == target_sr:
        return audio
    num_samples = int(len(audio) * target_sr / orig_sr)
    indices = np.linspace(0, len(audio) - 1, num_samples)
    return np.interp(indices, np.arange(len(audio)), audio).astype(np.float32)


def whisper_transcribe_bytes(data: bytes) -> Dict[str, Any]:
    """Transcribe in-memory audio bytes (WAV/PCM) using local Whisper tiny.

    Sets whisper_unavailable=True when Whisper itself could not be loaded, so
    the caller can fall back to Vosk instead of treating it as "no speech".
    """
    try:
        processor, model = _load_whisper()
    except Exception as e:
        return {"ok": False, "error": str(e), "whisper_unavailable": True}

    tmp_wav = None
    try:
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp.write(data)
        tmp.close()
        tmp_wav = tmp.name

        import wave as _wave

        wf = _wave.open(tmp_wav, "rb")
        sample_rate = wf.getframerate()
        n_channels = wf.getnchannels()
        sample_width = wf.getsampwidth()
        frames = wf.readframes(wf.getnframes())
        wf.close()

        # Convert to mono float32 numpy array in [-1, 1]
        if sample_width == 2:
            audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        elif sample_width == 1:
            audio = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128) / 128.0
        else:
            audio = np.frombuffer(frames, dtype=np.float32)

        if n_channels > 1:
            audio = audio.reshape(-1, n_channels).mean(axis=1)

        audio = _resample_audio(audio, sample_rate, 16000)

        # Whisper forward pass
        inputs = processor(audio, sampling_rate=16000, return_tensors="pt")
        input_features = inputs.input_features

        import torch

        with torch.no_grad():
            generated_ids = model.generate(input_features)

        transcription = processor.batch_decode(generated_ids, skip_special_tokens=True)[0]
    except Exception as e:
        return {"ok": False, "error": f"whisper transcription failed: {e}"}
    finally:
        if tmp_wav is not None:
            try:
                os.unlink(tmp_wav)
            except Exception:
                pass

    text = transcription.strip()
    if text:
        return {"ok": True, "text": text, "engine": "whisper-tiny"}
    return {"ok": False, "error": "no speech detected", "engine": "whisper-tiny"}


def whisper_stt(duration: int = 5, sample_rate: int = 16000) -> Dict[str, Any]:
    try:
        processor, model = _load_whisper()
    except Exception as e:
        # Do NOT call stt() here: stt() tries whisper_stt() first, so that pair
        # recursed until RecursionError. Report unavailability and let the
        # caller pick the Vosk fallback.
        return {"ok": False, "error": str(e), "whisper_unavailable": True}

    source = _pick_capture_source()

    if shutil.which("parecord") is None and shutil.which("arecord") is None:
        return {"ok": False, "error": "no recording tool (install pulseaudio-utils or alsa-utils)"}

    tmp_wav = None
    last_err = None
    for _attempt in range(2):
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        tmp.close()
        try:
            if shutil.which("parecord"):
                rec_cmd = ["parecord", "--file-format=wav", "--format=s16le",
                           "--rate=%d" % sample_rate, "--channels=1"]
                if source:
                    rec_cmd.append("--device=%s" % source)
                rec_cmd.append(tmp.name)
            else:
                rec_cmd = ["arecord", "-q", "-t", "wav",
                           "-f", "S16_LE", "-r", str(sample_rate), "-c", "1"]
                if source:
                    rec_cmd += ["-D", source]
                rec_cmd.append(tmp.name)

            try:
                proc = subprocess.Popen(rec_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            except FileNotFoundError:
                return {"ok": False, "error": "recording tool not found (install pulseaudio-utils or alsa-utils)"}

            try:
                proc.wait(timeout=duration)
            except subprocess.TimeoutExpired:
                try:
                    proc.send_signal(signal.SIGINT)
                except Exception:
                    pass
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        except Exception as e:
            last_err = f"recording error: {e}"
            try:
                os.unlink(tmp.name)
            except Exception:
                pass
            continue

        size = os.path.getsize(tmp.name) if os.path.exists(tmp.name) else 0
        if size > 44:
            tmp_wav = tmp.name
            break
        try:
            os.unlink(tmp.name)
        except Exception:
            pass

    if tmp_wav is None:
        return {"ok": False, "error": last_err or "microphone produced no audio (check mic is connected and not muted)", "source": source}

    try:
        import wave as _wave
        wf = _wave.open(tmp_wav, "rb")
        sr = wf.getframerate()
        n_channels = wf.getnchannels()
        sw = wf.getsampwidth()
        frames = wf.readframes(wf.getnframes())
        wf.close()

        if sw == 2:
            audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        elif sw == 1:
            audio = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128) / 128.0
        else:
            audio = np.frombuffer(frames, dtype=np.float32)

        if n_channels > 1:
            audio = audio.reshape(-1, n_channels).mean(axis=1)

        audio = _resample_audio(audio, sr, 16000)

        import torch
        inputs = processor(audio, sampling_rate=16000, return_tensors="pt")
        input_features = inputs.input_features
        with torch.no_grad():
            generated_ids = model.generate(input_features)
        transcription = processor.batch_decode(generated_ids, skip_special_tokens=True)[0]
    except Exception as e:
        return {"ok": False, "error": f"whisper transcription failed: {e}"}
    finally:
        try:
            os.unlink(tmp_wav)
        except Exception:
            pass

    text = transcription.strip()
    if text:
        return {"ok": True, "text": text, "engine": "whisper-tiny", "source": source, "duration": duration}
    return {"ok": False, "error": "no speech detected (captured audio but heard nothing; check the microphone is not muted and speak clearly)", "engine": "whisper-tiny", "source": source, "duration": duration}


# ---------------------------------------------------------------------------
# Voice Activity Detection + continuous dictation stream
# ---------------------------------------------------------------------------

def _rms_energy(audio: np.ndarray) -> float:
    """Root-mean-square energy of a mono float32 audio array in [-1, 1]."""
    if len(audio) == 0:
        return 0.0
    return float(np.sqrt(np.mean(audio.astype(np.float64) ** 2)))


def _pcm_to_wav_bytes(audio: np.ndarray, sample_rate: int = 16000) -> bytes:
    """Convert mono float32 numpy audio in [-1, 1] to WAV bytes (16-bit PCM)."""
    import io
    import wave as _wave

    pcm = np.clip(audio, -1.0, 1.0)
    pcm16 = (pcm * 32767).astype(np.int16)

    buf = io.BytesIO()
    with _wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm16.tobytes())
    return buf.getvalue()


def dictate_stream(
    sample_rate: int = 16000,
    chunk_ms: int = 300,
    energy_threshold: float = 0.02,
    silence_chunks: int = 4,
    max_utterance_s: int = 30,
    engine: str = "whisper",
):
    """Continuous dictation with VAD.

    Records from the microphone in small chunks, detects speech via RMS energy,
    and yields a transcription each time an utterance ends (silence detected).

    Yields dicts:
      {"event": "listening"}          -- waiting for speech to start
      {"event": "speech_start"}       -- speech detected, buffering
      {"event": "utterance", "text": ...} -- final transcription for this utterance
      {"event": "error", "error": ...}   -- something went wrong
      {"event": "stopped"}            -- stream ended
    """
    import time as _time
    import wave as _wave

    chunk_samples = int(sample_rate * chunk_ms / 1000)
    max_chunks = int(max_utterance_s * 1000 / chunk_ms)

    try:
        processor, model = _load_whisper()
        have_whisper = True
    except Exception:
        processor = model = None
        have_whisper = False

    if engine == "whisper" and not have_whisper:
        try:
            _load_vosk()
        except Exception as e:
            yield {"event": "error", "error": f"no STT engine available: {e}"}
            return

    source = _pick_capture_source()

    if shutil.which("parecord") is None and shutil.which("arecord") is None:
        yield {"event": "error", "error": "no recording tool (install pulseaudio-utils or alsa-utils)"}
        return

    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp.close()
    tmp_wav = tmp.name

    if shutil.which("parecord"):
        rec_cmd = [
            "parecord",
            "--file-format=wav",
            "--format=s16le",
            "--rate=%d" % sample_rate,
            "--channels=1",
        ]
        if source:
            rec_cmd.append("--device=%s" % source)
        rec_cmd.append(tmp_wav)
    else:
        rec_cmd = [
            "arecord", "-q", "-t", "wav",
            "-f", "S16_LE", "-r", str(sample_rate), "-c", "1",
        ]
        if source:
            rec_cmd += ["-D", source]
        rec_cmd.append(tmp_wav)

    try:
        proc = subprocess.Popen(rec_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    except FileNotFoundError:
        yield {"event": "error", "error": "recording tool not found (install pulseaudio-utils or alsa-utils)"}
        try:
            os.unlink(tmp_wav)
        except Exception:
            pass
        return

    _time.sleep(0.3)

    speech_buffer = []
    silent_run = 0
    in_speech = False
    chunks_recorded = 0

    try:
        while True:
            try:
                wf = _wave.open(tmp_wav, "rb")
                sw = wf.getsampwidth()
                n_channels = wf.getnchannels()
                sr = wf.getframerate()
                total_frames = wf.getnframes()
                if total_frames < chunks_recorded + chunk_samples:
                    wf.close()
                    _time.sleep(chunk_ms / 1000.0)
                    continue
                wf.setpos(chunks_recorded)
                frames_to_read = min(chunk_samples, total_frames - chunks_recorded)
                raw = wf.readframes(frames_to_read)
                wf.close()
                chunks_recorded += frames_to_read
            except Exception:
                _time.sleep(chunk_ms / 1000.0)
                continue

            if len(raw) == 0:
                _time.sleep(chunk_ms / 1000.0)
                continue

            if sw == 2:
                audio_chunk = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            elif sw == 1:
                audio_chunk = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128) / 128.0
            else:
                audio_chunk = np.frombuffer(raw, dtype=np.float32)

            if n_channels > 1:
                audio_chunk = audio_chunk.reshape(-1, n_channels).mean(axis=1)

            energy = _rms_energy(audio_chunk)

            if energy > energy_threshold:
                if not in_speech:
                    in_speech = True
                    silent_run = 0
                    speech_buffer = [audio_chunk]
                    yield {"event": "speech_start"}
                else:
                    speech_buffer.append(audio_chunk)
                continue

            if in_speech:
                speech_buffer.append(audio_chunk)
                silent_run += 1
                if silent_run >= silence_chunks or len(speech_buffer) >= max_chunks:
                    utterance = np.concatenate(speech_buffer)
                    result = _transcribe_audio(utterance, sr, processor, model, have_whisper, engine)
                    if result.get("ok"):
                        yield {"event": "utterance", "text": result["text"], "engine": result.get("engine", engine)}
                    else:
                        yield {"event": "error", "error": result.get("error", "transcription failed")}
                    in_speech = False
                    silent_run = 0
                    speech_buffer = []
            else:
                yield {"event": "listening"}

    except GeneratorExit:
        pass
    except Exception as e:
        yield {"event": "error", "error": f"dictation error: {e}"}
    finally:
        try:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
        except Exception:
            pass
        try:
            os.unlink(tmp_wav)
        except Exception:
            pass
        yield {"event": "stopped"}


def _transcribe_audio(audio: np.ndarray, sample_rate: int, processor, model, have_whisper: bool, engine: str) -> dict:
    """Transcribe a mono float32 numpy audio array using Whisper or Vosk."""
    if engine == "whisper" and have_whisper:
        try:
            import torch
            audio = _resample_audio(audio, sample_rate, 16000)
            inputs = processor(audio, sampling_rate=16000, return_tensors="pt")
            input_features = inputs.input_features
            with torch.no_grad():
                generated_ids = model.generate(input_features)
            text = processor.batch_decode(generated_ids, skip_special_tokens=True)[0].strip()
            if text:
                return {"ok": True, "text": text, "engine": "whisper-tiny"}
            return {"ok": False, "error": "no speech detected"}
        except Exception as e:
            return {"ok": False, "error": f"whisper failed: {e}"}
    else:
        try:
            import json as _json
            from vosk import Model as VoskModel, KaldiRecognizer
            wav_bytes = _pcm_to_wav_bytes(audio, sample_rate)
            tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
            tmp.write(wav_bytes)
            tmp.close()
            try:
                vosk_model, RecognizerCls = _load_vosk()
                wf = _wave_open_local(tmp.name)
                rec = RecognizerCls(vosk_model, wf.getframerate())
                rec.SetWords(True)
                result_text = ""
                while True:
                    data = wf.readframes(4000)
                    if len(data) == 0:
                        break
                    if rec.AcceptWaveform(data):
                        result_text += " " + _json.loads(rec.Result()).get("text", "")
                result_text += " " + _json.loads(rec.FinalResult()).get("text", "")
                wf.close()
            finally:
                try:
                    os.unlink(tmp.name)
                except Exception:
                    pass
            text = result_text.strip()
            if text:
                return {"ok": True, "text": text, "engine": "vosk"}
            return {"ok": False, "error": "no speech detected"}
        except Exception as e:
            return {"ok": False, "error": f"vosk failed: {e}"}


def _wave_open_local(path):
    import wave as _wave
    return _wave.open(path, "rb")


def transcribe_bytes(data: bytes) -> Dict[str, Any]:
    """Transcribe in-memory audio bytes (WAV/PCM) captured by the browser.

    Used by the /voice/transcribe endpoint so the live microphone is the one in
    the browser (via getUserMedia), not the server's default device.

    Tries Whisper tiny first; falls back to Vosk if Whisper is unavailable.
    """
    # Whisper tiny first. Only fall through to Vosk when Whisper is genuinely
    # unavailable — "no speech detected" must not trigger a second decode.
    try:
        whisper_result = whisper_transcribe_bytes(data)
    except Exception as e:
        whisper_result = {"ok": False, "error": str(e), "whisper_unavailable": True}
    if whisper_result.get("ok") or not whisper_result.get("whisper_unavailable"):
        return whisper_result

    # Fall back to Vosk
    try:
        model, RecognizerCls = _load_vosk()
    except Exception as e:
        return {"ok": False, "error": str(e)}

    tmp_wav = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    try:
        tmp_wav.write(data)
        tmp_wav.close()
        import wave as _wave

        wf = _wave.open(tmp_wav.name, "rb")
        rec = RecognizerCls(model, wf.getframerate())
        rec.SetWords(True)
        result_text = ""
        while True:
            chunk = wf.readframes(4000)
            if len(chunk) == 0:
                break
            if rec.AcceptWaveform(chunk):
                result_text += " " + json.loads(rec.Result()).get("text", "")
        result_text += " " + json.loads(rec.FinalResult()).get("text", "")
        wf.close()
    except Exception as e:
        return {"ok": False, "error": f"transcription failed: {e}"}
    finally:
        try:
            os.unlink(tmp_wav.name)
        except Exception:
            pass

    text = result_text.strip()
    if text:
        return {"ok": True, "text": text, "engine": "vosk"}
    return {"ok": False, "error": "no speech detected", "engine": "vosk"}

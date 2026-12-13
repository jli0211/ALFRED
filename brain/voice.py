# brain/voice.py
import whisper
import pyaudio
import wave
import pyttsx3
import tempfile
import os
import threading
import struct
import pvporcupine
import warnings
from brain import hud
# suppress FP16 warning
warnings.filterwarnings("ignore", message="FP16 is not supported on CPU")
class VoiceInput:
    def __init__(self, model_size: str = "base"):
        print("Loading whisper model...")
        self.model = whisper.load_model(model_size)
        self.audio = pyaudio.PyAudio()
        self.sample_rate = 16000
        self.chunk_size = 512

    def listen(self, duration: int = 5) -> str:
        """Record audio and transcribe to text."""
        print("Listening...")
        frames = []

        stream = self.audio.open(
            format=pyaudio.paInt16,
            channels=1,
            rate=self.sample_rate,
            input=True,
            frames_per_buffer=self.chunk_size
        )

        for _ in range(0, int(self.sample_rate / self.chunk_size * duration)):
            data = stream.read(self.chunk_size)
            frames.append(data)

        stream.stop_stream()
        stream.close()

        # save to temp file and transcribe
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            wf = wave.open(f.name, "wb")
            wf.setnchannels(1)
            wf.setsampwidth(self.audio.get_sample_size(pyaudio.paInt16))
            wf.setframerate(self.sample_rate)
            wf.writeframes(b"".join(frames))
            wf.close()

            result = self.model.transcribe(f.name)
            os.unlink(f.name)
            return result["text"].strip()

    def listen_until_silence(self, silence_threshold: int = 500, silence_duration: float = 1.5) -> str:
        """Record until user stops talking."""
        frames = []
        silent_chunks = 0
        max_silent_chunks = int(self.sample_rate / self.chunk_size * silence_duration)
        started_talking = False

        stream = self.audio.open(
            format=pyaudio.paInt16,
            channels=1,
            rate=self.sample_rate,
            input=True,
            frames_per_buffer=self.chunk_size
        )

        print("Listening...")
        while True:
            data = stream.read(self.chunk_size)
            frames.append(data)

            # check volume level
            amplitude = max(struct.unpack(f"{self.chunk_size}h", data))
            hud.emit("level", value=min(1.0, amplitude / 12000))   # makes the orb pulse with your voice

            if amplitude > silence_threshold:
                started_talking = True
                silent_chunks = 0
            elif started_talking:
                silent_chunks += 1
                if silent_chunks > max_silent_chunks:
                    break

        stream.stop_stream()
        stream.close()

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            wf = wave.open(f.name, "wb")
            wf.setnchannels(1)
            wf.setsampwidth(self.audio.get_sample_size(pyaudio.paInt16))
            wf.setframerate(self.sample_rate)
            wf.writeframes(b"".join(frames))
            wf.close()

            result = self.model.transcribe(f.name)
            os.unlink(f.name)
            return result["text"].strip()


class VoiceOutput:
    def __init__(self):
        self.engine = pyttsx3.init()
        self._configure()

    def _configure(self):
        # set voice properties
        voices = self.engine.getProperty("voices")
        # pick a deeper voice for ALFRED
        for voice in voices:
            if "daniel" in voice.name.lower() or "alex" in voice.name.lower():
                self.engine.setProperty("voice", voice.id)
                break
        self.engine.setProperty("rate", 175)    # speed
        self.engine.setProperty("volume", 0.9)  # volume

    def speak(self, text: str):
        """Convert text to speech."""
        # strip markdown formatting before speaking
        import re
        text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)  # bold
        text = re.sub(r"\*(.+?)\*", r"\1", text)        # italic
        text = re.sub(r"`(.+?)`", r"\1", text)           # code
        text = re.sub(r"#+\s", "", text)                 # headers
        self.engine.say(text)
        self.engine.runAndWait()

    def speak_async(self, text: str):
        """Speak without blocking the main thread."""
        thread = threading.Thread(target=self.speak, args=(text,))
        thread.start()

class WakeWord:
    def __init__(self, keyword: str = "hey jarvis"):
        import sounddevice as sd
        import numpy as np
        from openwakeword.model import Model
        
        self.sd = sd
        self.np = np
        self.keyword = keyword
        self.sample_rate = 16000
        self.chunk_size = 1280

        try:
            self.model = Model(wakeword_models=["hey_jarvis"])
            self.enabled = True
            print(f"Wake word enabled: '{keyword}'")
        except Exception as e:
            print(f"Wake word disabled: {e}")
            self.enabled = False

    def wait_for_wake_word(self):
        if not self.enabled:
            return

        print(f"Waiting for wake word: '{self.keyword}'...")
        with self.sd.InputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype='int16',
            blocksize=self.chunk_size
        ) as stream:
            while True:
                data, _ = stream.read(self.chunk_size)
                audio_chunk = self.np.squeeze(data)
                prediction = self.model.predict(audio_chunk)

                for key, value in prediction.items():
                    if value > 0.5:
                        return
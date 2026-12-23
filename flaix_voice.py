"""Local, bounded Catalan speech for Sofà Party. No cloud TTS calls or text logs.
Piper and its Pau model are obtained from their upstream sources; see Llicencies.txt.
"""
import collections
import hashlib
import io
import json
import os
import re
import sys
import threading
import time
import unicodedata
import urllib.request
import wave
from pathlib import Path

MODEL_BASE = 'https://huggingface.co/rhasspy/piper-voices/resolve/664c651454f055ed34bd83f09e024ffbc0da09ac/ca/ca_ES/upc_pau/x_low/'
MODEL_FILES = {
    'pau.onnx': ('ca_ES-upc_pau-x_low.onnx','c936a1a78b0a795af3c2422a0f2edb26303c389ff961616902ba12e26b489071'),
    'pau.onnx.json': ('ca_ES-upc_pau-x_low.onnx.json','84f619cf957d7e58220e4a35a5175f7fef7e53b4599459b13ea1c17979c06af8'),
}
_model = None
_lock = threading.BoundedSemaphore(1)
_quota = collections.deque()
_quota_lock = threading.Lock()


def clean_text(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 144:
        raise ValueError('invalid text length')
    value = unicodedata.normalize('NFC', value)
    value = ''.join(c if unicodedata.category(c)[0] in 'LNM' or c in " ’'·.,!?:-" else ' ' for c in value)
    value = re.sub(r'\s+', ' ', value).strip()
    if not value or not any(c.isalnum() for c in value):
        raise ValueError('empty speech')
    return value


def download(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    for name, (source, expected) in MODEL_FILES.items():
        url = MODEL_BASE+source
        for attempt in range(3):
            try:
                request=urllib.request.Request(url,headers={'User-Agent':'SofaParty/1.0'})
                with urllib.request.urlopen(request,timeout=90) as response:
                    data=response.read(34_000_000)
                if hashlib.sha256(data).hexdigest()!=expected:
                    raise RuntimeError('Voice asset checksum mismatch')
                (directory/name).write_bytes(data)
                break
            except Exception:
                if attempt==2: raise
                time.sleep(2)


def load_model(model_path):
    # Model and inference run only on the game's existing server.
    import onnxruntime as ort
    ort.disable_telemetry_events()
    from piper import PiperVoice, SynthesisConfig
    from piper.config import PiperConfig
    from piper.voice import ESPEAK_DATA_DIR
    opts=ort.SessionOptions()
    opts.intra_op_num_threads=1
    opts.inter_op_num_threads=1
    opts.execution_mode=ort.ExecutionMode.ORT_SEQUENTIAL
    opts.enable_cpu_mem_arena=False
    path=Path(model_path)
    config=PiperConfig.from_dict(json.loads(Path(str(path)+'.json').read_text()))
    voice=PiperVoice(config=config,session=ort.InferenceSession(str(path),sess_options=opts,providers=['CPUExecutionProvider']),espeak_data_dir=ESPEAK_DATA_DIR)
    return voice, SynthesisConfig(length_scale=.92,noise_scale=.55,volume=.93)


def chunks(text, limit=44):
    result=[]
    for word in text.split():
        if result and len(result[-1])+len(word)+1<=limit:
            result[-1]+=' '+word
        else:
            result.extend(word[i:i+limit] for i in range(0,len(word),limit))
    return result


def render(loaded, text):
    voice, config=loaded
    output=io.BytesIO()
    # Bound neural sequence length even for a long list of tied players.
    with wave.open(output,'wb') as out:
        out.setnchannels(1);out.setsampwidth(2);out.setframerate(voice.config.sample_rate)
        for i, part in enumerate(chunks(clean_text(text))):
            part_buffer=io.BytesIO()
            with wave.open(part_buffer,'wb') as wav:
                voice.synthesize_wav(part,wav,syn_config=config)
            with wave.open(io.BytesIO(part_buffer.getvalue()),'rb') as wav:
                if i: out.writeframes(b'\0\0' * (wav.getframerate()//12))
                out.writeframes(wav.readframes(wav.getnframes()))
    return output.getvalue()


def say(value):
    global _model
    text=clean_text(value)
    path=os.environ.get('FLAIX_MODEL')
    if not path or not Path(path).is_file():
        raise RuntimeError('speech model unavailable')
    now=time.monotonic()
    with _quota_lock:
        while _quota and now-_quota[0]>60: _quota.popleft()
        if len(_quota)>=90: raise BlockingIOError('speech rate limit')
        _quota.append(now)
    if not _lock.acquire(timeout=2): raise BlockingIOError('speech busy')
    try:
        if _model is None: _model=load_model(path)
        audio=render(_model,text)
        if not 44<len(audio)<=900_000: raise RuntimeError('invalid audio')
        return audio
    finally:
        _lock.release()

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--download':download(sys.argv[2])
    else: raise SystemExit('Usage: python flaix_voice.py --download DIRECTORY')

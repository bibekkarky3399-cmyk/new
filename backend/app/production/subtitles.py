"""Subtitle generation. Timing is proportional to text length inside each scene."""
import importlib.util
import re
import textwrap


PAUSE = re.compile(r'\[pause(?:\s+(\d+(?:\.\d+)?))?\]', re.I)


def spoken(text: str) -> str:
    """Narration as a viewer hears it, without [pause] marks. Used for subtitles and word counts."""
    return re.sub(r'[ \t]{2,}', ' ', PAUSE.sub(' ', text or '')).strip()


def whisper_available() -> bool:
    """True when faster-whisper is installed. Word-level alignment is optional and not bundled."""
    return importlib.util.find_spec('faster_whisper') is not None


def _stamp(seconds: float) -> str:
    ms = max(0, round(seconds * 1000))
    return f'{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}'


def build_proportional_srt(scenes: list[dict], max_chars: int = 42) -> str:
    cues, start = [], 0.0
    for scene in scenes:
        end = start + float(scene.get('duration') or 0)
        text = ' '.join(spoken(str(scene.get('narration') or '')).split())
        chunks = textwrap.wrap(text, max_chars, break_long_words=False) if text else []
        total = sum(map(len, chunks))
        cursor = start
        for i, chunk in enumerate(chunks):
            stop = end if i == len(chunks) - 1 else cursor + (end - start) * len(chunk) / total
            cues.append(f'{len(cues) + 1}\n{_stamp(cursor)} --> {_stamp(stop)}\n{chunk}\n')
            cursor = stop
        start = end
    return '\n'.join(cues)

"""T-041 (owner): one motivational sentence per day on the login page, from apps/core/data/daily_sentences.txt
(one sentence per line; the owner edits that file only). Picked by the Tehran date — display only."""
from functools import lru_cache
from pathlib import Path

from django.utils import timezone

SENTENCES_FILE = Path(__file__).resolve().parent / "data" / "daily_sentences.txt"


@lru_cache(maxsize=1)
def load_sentences(path=SENTENCES_FILE):
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return ()
    return tuple(s.strip() for s in lines if s.strip() and not s.strip().startswith("#"))


def sentence_for(day, sentences=None):
    """The sentence for a date: the list in order, one per day, then it starts again. "" when the list is empty."""
    sentences = load_sentences() if sentences is None else sentences
    return sentences[day.toordinal() % len(sentences)] if sentences else ""


def today_sentence():
    return sentence_for(timezone.localdate())

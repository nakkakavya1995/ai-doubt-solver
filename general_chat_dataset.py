import json
import os
import re

_DATASET_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "general_chat_dataset.json")
_DEFAULT_NON_ACADEMIC_REPLY = "I am sorry, the dataset is unavailable for general or non-academic questions. Please ask a subject-related academic question."
_FILLER_WORDS = re.compile(r"\b(please|pls|plz|dear|sir|mam|maam|bro|friend|bot|ai|tutor)\b")
_DATASET_CACHE = None


def _normalize_text(text):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", str(text or "").lower())).strip()


def load_general_chat_dataset():
    global _DATASET_CACHE
    if _DATASET_CACHE is not None:
        return _DATASET_CACHE
    try:
        with open(_DATASET_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        pattern_map = {}
        for intent in data.get("intents", []):
            resp = str(intent.get("response") or "").strip()
            if not resp:
                continue
            for pat in intent.get("patterns", []):
                norm_pat = _normalize_text(pat)
                if norm_pat:
                    pattern_map[norm_pat] = resp
        _DATASET_CACHE = {
            "default_non_academic_reply": str(data.get("default_non_academic_reply") or _DEFAULT_NON_ACADEMIC_REPLY),
            "pattern_map": pattern_map,
        }
    except Exception:
        _DATASET_CACHE = {
            "default_non_academic_reply": _DEFAULT_NON_ACADEMIC_REPLY,
            "pattern_map": {"hi": "Hi", "hello": "Hello", "hey": "Hey"},
        }
    return _DATASET_CACHE


def get_default_non_academic_reply():
    return load_general_chat_dataset()["default_non_academic_reply"]


def match_general_chat_reply(text):
    norm = _normalize_text(text)
    if not norm:
        return None
    pattern_map = load_general_chat_dataset()["pattern_map"]
    if norm in pattern_map:
        return pattern_map[norm]
    stripped = re.sub(r"\s+", " ", _FILLER_WORDS.sub("", norm)).strip()
    if stripped and stripped in pattern_map:
        return pattern_map[stripped]
    return None

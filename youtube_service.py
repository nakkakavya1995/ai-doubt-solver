import json
import os
import re
import requests

_YT_CACHE = {}

_SUBJECT_FALLBACKS = {
    "mathematics": {
        "video_id": "WUvTyaaNkzM",
        "title": "The Essence of Calculus & Mathematical Concepts",
        "channel": "3Blue1Brown",
        "duration": "17:04",
    },
    "physics": {
        "video_id": "kKKM8Y-u7ds",
        "title": "Newton's Laws: Crash Course Physics #5",
        "channel": "CrashCourse",
        "duration": "11:04",
    },
    "chemistry": {
        "video_id": "FSyAehMdpyI",
        "title": "The Nucleus: Crash Course Chemistry #1",
        "channel": "CrashCourse",
        "duration": "10:12",
    },
    "computer science": {
        "video_id": "rfscVS0vtbw",
        "title": "Programming & Problem Solving Concepts Tutorial",
        "channel": "freeCodeCamp.org",
        "duration": "26:52",
    },
    "biology": {
        "video_id": "URUJD5NEXC8",
        "title": "Biology: Cell Structure & Core Concepts",
        "channel": "Nucleus Medical Media",
        "duration": "7:22",
    },
    "english": {
        "video_id": "WqhlG3Vakw8",
        "title": "Step-by-Step Academic Concept Breakdown",
        "channel": "Educational Tutor",
        "duration": "12:56",
    },
}

_KEYWORD_FALLBACKS = [
    (("binary search", "algorithm", "dsa"), {
        "video_id": "DE-ye0t0oxE",
        "title": "Binary Search Algorithm Explained Step by Step",
        "channel": "Telusko",
        "duration": "9:22",
    }),
    (("pythagoras", "pythagorean", "triangle"), {
        "video_id": "WqhlG3Vakw8",
        "title": "The Pythagorean Theorem Explained",
        "channel": "Math Antics",
        "duration": "12:56",
    }),
    (("calculus", "limit", "derivative", "integral"), {
        "video_id": "WUvTyaaNkzM",
        "title": "The Essence of Calculus",
        "channel": "3Blue1Brown",
        "duration": "17:04",
    }),
    (("newton", "force", "motion", "kinematic", "kinetic"), {
        "video_id": "kKKM8Y-u7ds",
        "title": "Newton's Laws: Crash Course Physics #5",
        "channel": "CrashCourse",
        "duration": "11:04",
    }),
    (("atom", "molecule", "chemical", "reaction", "periodic"), {
        "video_id": "FSyAehMdpyI",
        "title": "The Nucleus: Crash Course Chemistry #1",
        "channel": "CrashCourse",
        "duration": "10:12",
    }),
    (("cell", "dna", "mitosis", "biology", "photosynthesis"), {
        "video_id": "URUJD5NEXC8",
        "title": "Biology: Cell Structure",
        "channel": "Nucleus Medical Media",
        "duration": "7:22",
    }),
    (("python", "java", "c++", "loop", "function", "code", "bug"), {
        "video_id": "rfscVS0vtbw",
        "title": "Python & Coding Fundamentals Tutorial",
        "channel": "freeCodeCamp.org",
        "duration": "26:52",
    }),
]


def build_video_payload(video_id, title, channel="", duration="", search_query=""):
    vid = str(video_id or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
        return None
    return {
        "video_id": vid,
        "title": str(title or "Educational Video Tutorial").strip(),
        "channel": str(channel or "YouTube").strip(),
        "duration": str(duration or "").strip(),
        "search_query": str(search_query or "").strip(),
        "watch_url": f"https://www.youtube.com/watch?v={vid}",
        "embed_url": f"https://www.youtube.com/embed/{vid}?rel=0",
        "thumbnail_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
    }


def _clean_search_phrase(text, max_words=10):
    cleaned = re.sub(r"https?://\S+", " ", str(text or ""))
    cleaned = re.sub(r"[\\`*_#${}\[\]()<>\"']+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    words = [w for w in cleaned.split(" ") if w]
    return " ".join(words[:max_words])


def _is_generic_greeting(text):
    norm = re.sub(r"[^a-z\s]", "", str(text or "").lower()).strip()
    return norm in {"hi", "hello", "hey", "hi there", "hello there", "good morning", "good evening", "good afternoon", "thanks", "thank you"}


def _build_youtube_search_query(query="", subject="", code_language="", topic_hint=""):
    q_phrase = _clean_search_phrase(query, max_words=10)
    hint_phrase = _clean_search_phrase(topic_hint, max_words=8)
    lang = _clean_search_phrase(code_language, max_words=2)
    subj = _clean_search_phrase(subject, max_words=3)

    if _is_generic_greeting(q_phrase):
        base = hint_phrase if (hint_phrase and not _is_generic_greeting(hint_phrase)) else "effective study habits learning techniques"
    elif q_phrase.lower().startswith("solve question from uploaded") or q_phrase.lower().startswith("problem statement from"):
        base = hint_phrase or subj or "academic problem solving"
    elif len(q_phrase.split()) < 3 and hint_phrase:
        base = f"{q_phrase} {hint_phrase}"
    else:
        base = q_phrase or hint_phrase or subj or "academic concept"

    parts = [base]
    if lang and lang.lower() not in base.lower():
        parts.append(lang)
    if subj and subj.lower() not in base.lower() and subj.lower() != "general":
        parts.append(subj)
    if "explained" not in base.lower() and "tutorial" not in base.lower():
        parts.append("explained")
    return " ".join(p for p in parts if p).strip()[:120]


def _search_youtube_api_v3(search_query):
    api_key = os.getenv("YOUTUBE_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        resp = requests.get(
            "https://www.googleapis.com/youtube/v3/search",
            params={
                "part": "snippet",
                "q": search_query,
                "type": "video",
                "videoEmbeddable": "true",
                "maxResults": 3,
                "key": api_key,
            },
            timeout=5,
        )
        if resp.status_code != 200:
            return None
        for item in resp.json().get("items", []):
            vid = (item.get("id") or {}).get("videoId", "")
            snippet = item.get("snippet") or {}
            payload = build_video_payload(
                video_id=vid,
                title=snippet.get("title"),
                channel=snippet.get("channelTitle"),
                search_query=search_query,
            )
            if payload:
                return payload
    except Exception:
        pass
    return None


def _search_youtube_web(search_query):
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept-Language": "en-US,en;q=0.9",
        }
        resp = requests.get(
            "https://www.youtube.com/results",
            params={"search_query": search_query},
            headers=headers,
            timeout=5,
        )
        if resp.status_code != 200:
            return None
        match = re.search(r"var ytInitialData = (\{.*?\});</script>", resp.text)
        if not match:
            return None
        data = json.loads(match.group(1))
        contents = (
            data.get("contents", {})
            .get("twoColumnSearchResultsRenderer", {})
            .get("primaryContents", {})
            .get("sectionListRenderer", {})
            .get("contents", [])
        )
        for section in contents:
            items = section.get("itemSectionRenderer", {}).get("contents", [])
            for item in items:
                vr = item.get("videoRenderer")
                if not isinstance(vr, dict):
                    continue
                vid = str(vr.get("videoId") or "").strip()
                url_path = (
                    vr.get("navigationEndpoint", {})
                    .get("commandMetadata", {})
                    .get("webCommandMetadata", {})
                    .get("url", "")
                )
                if "/shorts/" in url_path:
                    continue
                title = "".join(r.get("text", "") for r in vr.get("title", {}).get("runs", []))
                channel = "".join(r.get("text", "") for r in vr.get("ownerText", {}).get("runs", []))
                duration = vr.get("lengthText", {}).get("simpleText", "")
                payload = build_video_payload(vid, title, channel, duration, search_query)
                if payload:
                    return payload
    except Exception:
        pass
    return None


def _fallback_video(search_query, subject=""):
    combined = f"{search_query} {subject}".lower()
    for keywords, meta in _KEYWORD_FALLBACKS:
        if any(kw in combined for kw in keywords):
            return build_video_payload(
                meta["video_id"], meta["title"], meta["channel"], meta["duration"], search_query
            )
    subj_meta = _SUBJECT_FALLBACKS.get(str(subject or "").strip().lower(), _SUBJECT_FALLBACKS["mathematics"])
    return build_video_payload(
        subj_meta["video_id"], subj_meta["title"], subj_meta["channel"], subj_meta["duration"], search_query
    )


def find_youtube_video(query="", subject="", code_language="", topic_hint=""):
    search_query = _build_youtube_search_query(
        query=query, subject=subject, code_language=code_language, topic_hint=topic_hint
    )
    cache_key = search_query.lower()
    if cache_key in _YT_CACHE:
        return dict(_YT_CACHE[cache_key])

    video = _search_youtube_api_v3(search_query)
    if not video:
        video = _search_youtube_web(search_query)
    if not video:
        video = _fallback_video(search_query, subject=subject)

    if video:
        if len(_YT_CACHE) > 200:
            _YT_CACHE.clear()
        _YT_CACHE[cache_key] = dict(video)
    return video

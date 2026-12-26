"""Voice dictation agent logic (backend-only).

Inspired by the Notype project (https://github.com/nishant-Tiwari24/notype,
MIT) — hold/toggle-to-talk dictation that cleans filler, respects a custom
vocabulary, rewrites selected text from a spoken edit instruction, and
routes spoken commands to apps/search. This is an original Python
implementation for Victus: no native app is copied or run, no audio is
stored, and nothing leaves the machine except through the provider the
user has already configured in Victus' brain settings (local-first;
deterministic cleanup works fully offline with no provider at all).

Transcripts are treated as untrusted text: cleanup returns text only,
routing returns a description of the intended destination, and actual
desktop actions still go through Victus' approval-gated app control.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from .executor import now

EMPTY_SENTINEL = "EMPTY"

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

_FILLER_WORDS = {
    "um",
    "umm",
    "uh",
    "uhh",
    "ugh",
    "er",
    "erm",
    "ahh",
    "hmm",
    "mm",
}
_DISCOURSE_PHRASES = (
    "you know what i mean",
    "you know",
    "i mean",
    "kind of",
    "sort of",
    "i guess",
)
# sentence-initial discourse that carries no meaning on its own
_LEADING_FILLER = (
    "okay so",
    "ok so",
    "alright so",
    "hey so",
    "yeah so",
    "well so",
    "so basically",
    "so basically,",
    "basically",
    "actually",
    "literally",
    "well",
    "so",
    "okay",
    "alright",
)
_NUMBER_WORDS = {
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
    "hundred": 100,
}
# built-in app names a spoken route may target (mirrors app_control allowlist)
KNOWN_ROUTE_APPS = {
    "chrome",
    "whatsapp",
    "firefox",
    "brave",
    "telegram",
    "discord",
    "slack",
    "edge",
    "vscode",
    "vs code",
    "code",
    "cursor",
    "terminal",
    "powershell",
    "cmd",
    "command prompt",
    "notepad",
    "gmail",
    "outlook",
    "youtube",
    "github",
    "google",
    "explorer",
    "calculator",
}
TERMINAL_APPS = {"terminal", "powershell", "cmd", "command prompt", "shell"}


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _sentence_split(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p for p in (x.strip() for x in parts) if p]


def _capitalize_sentences(text: str) -> str:
    def cap(match: re.Match[str]) -> str:
        prefix, word = match.group(1), match.group(2)
        return prefix + word[:1].upper() + word[1:]

    text = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m.group(1) + m.group(2).upper(), text)
    return text


# ---------------------------------------------------------------------------
# self-correction ("no wait ...", "scratch that ...", "nahi nahi ...")
# ---------------------------------------------------------------------------

_RESET_ALL = (
    "scratch all that",
    "scratch everything",
    "let me start over",
    "start all over",
)
_RESET_ONE = (
    "scratch that",
    "delete that",
    "strike that",
    "never mind that",
    "forget that",
)


def _longest_common_run(a: list[str], b: list[str]) -> tuple[int, int, int]:
    """(length, start_in_a, start_in_b) of longest common contiguous run."""
    best = (0, -1, -1)
    for i in range(len(a)):
        for j in range(len(b)):
            k = 0
            while i + k < len(a) and j + k < len(b) and a[i + k].lower() == b[j + k].lower():
                k += 1
            if k > best[0]:
                best = (k, i, j)
    return best


_DAYS = {
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
    "kal",
    "aaj",
    "parso",
}
_MONTHS = {
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
}


def _word_category(word: str) -> str | None:
    w = re.sub(r"[^a-z0-9:]", "", word.lower())
    if w in _DAYS:
        return "day"
    if w in _MONTHS:
        return "month"
    if w in _NUMBER_WORDS or w.isdigit():
        return "number"
    if re.fullmatch(r"\d{1,2}:\d{2}", w) or w in {"am", "pm"}:
        return "time"
    return None


def _apply_correction(before: str, after: str) -> str:
    """Merge a corrected statement (`after`) into what came before it."""
    b_words = before.split()
    a_words = after.split()
    if not b_words:
        return after
    if not a_words:
        return before
    run_len, b_start, _a_start = _longest_common_run(b_words, a_words)
    if run_len >= 2:
        # e.g. "kal milte hain nahi nahi parso milte hain office mein":
        # the corrected version shares "milte hain" -> keep the correction,
        # plus any words that only existed after the shared run before it.
        tail = b_words[b_start + run_len :]
        tail = [w for w in tail if w.lower() not in {x.lower() for x in a_words}]
        return " ".join(a_words + tail)
    # replace the most recent word of the same kind (day/number/...) as the
    # first corrected word: "meet tuesday ... no wait thursday",
    # "order ten chairs make that twelve"
    cat = _word_category(a_words[0])
    idx = -1
    if cat:
        for i in range(len(b_words) - 1, -1, -1):
            if _word_category(b_words[i]) == cat:
                idx = i
                break
    if idx < 0:
        if cat:
            # no word of that kind before: correction is an addition
            return " ".join(b_words + a_words)
        idx = len(b_words) - 1
    tail = b_words[idx + 1 :]
    rest = a_words[1:]
    if tail and all(w.lower() in {x.lower() for x in rest} for w in tail):
        tail = []
    return " ".join(b_words[:idx] + [a_words[0]] + rest + tail)


_CORRECTION_PATTERNS = (
    r"no\s+wait",
    r"nahi\s+nahi",
    r"make\s+that",
    r"or\s+rather",
    r"no\s+(?=(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|\d)\b)",
)


def _handle_self_corrections(text: str) -> str:
    lowered = text.lower()
    # reset-everything phrases keep only what follows the last one
    cut = -1
    cut_len = 0
    for phrase in _RESET_ALL:
        idx = lowered.rfind(phrase)
        if idx > cut:
            cut = idx
            cut_len = len(phrase)
    if cut >= 0:
        text = text[cut + cut_len :].lstrip(" ,.;:")
        lowered = text.lower()
    # reset-previous-statement phrases drop everything before them
    for phrase in _RESET_ONE:
        m = re.search(r"\b" + re.escape(phrase) + r"\b", lowered)
        if m:
            text = text[m.end() :].lstrip(" ,.;:")
            lowered = text.lower()
            break
    # correction markers, left to right (sequential application means the
    # last correction of a statement wins)
    for _ in range(5):
        found = None
        for pat in _CORRECTION_PATTERNS:
            m = re.search(r"(?:^|\s)(?:" + pat + r")(?=\b)", text.lower())
            if m and (found is None or m.start() < found[0]):
                # marker span excluding the consumed leading separator
                mstart = m.start()
                mend = m.end()
                seg = text[mstart:mend]
                lead = len(seg) - len(seg.lstrip())
                trail = len(seg) - len(seg.rstrip())
                found = (mstart, mstart + lead, mend - trail)
        if not found:
            break
        _sep_start, start, end = found
        before = text[:start].rstrip(" ,.;:")
        after = text[end:].lstrip(" ,.;:")
        if not before:
            # marker at the very start carries meaning ("No wait, for me
            # there..."): keep its words instead of correcting nothing.
            marker_words = text[start:end]
            keep = marker_words[:1].upper() + marker_words[1:].lower() + ","
            text = keep + " " + text[end:].lstrip(" ,")
            continue
        a_words = after.split()
        b_words = before.split()
        run_len, _bs, _as = _longest_common_run(b_words, a_words)
        if a_words and run_len < 2 and _word_category(a_words[0]) is None and len(a_words) > 3:
            # looks like an added clause, not a replacement: drop only the marker
            text = before + " " + after
            continue
        text = _apply_correction(before, after)
    return text


# ---------------------------------------------------------------------------
# vocabulary / context spelling hints
# ---------------------------------------------------------------------------


def _vocabulary_terms(vocabulary: Iterable[str] | None, context: str = "") -> list[str]:
    terms: list[str] = []
    seen: set[str] = set()
    for term in vocabulary or ():
        t = str(term).strip()
        if t and t.lower() not in seen:
            seen.add(t.lower())
            terms.append(t)
    # capitalized words in nearby context are spelling hints too
    for m in re.finditer(r"\b[A-Z][a-zA-Z]{2,}\b", context or ""):
        t = m.group(0)
        if t.lower() not in seen and t not in {"The", "This", "That"}:
            seen.add(t.lower())
            terms.append(t)
    return terms


def _apply_vocabulary(text: str, terms: Sequence[str]) -> str:
    if not terms:
        return text
    # multi-word terms first (canonical casing/spelling)
    for term in sorted((t for t in terms if " " in t), key=len, reverse=True):
        text = re.sub(re.escape(term), term, text, flags=re.IGNORECASE)
    singles = [t for t in terms if " " not in t]

    def fix(m: re.Match[str]) -> str:
        word = m.group(0)
        low = word.lower().strip("'")
        for term in singles:
            tlow = term.lower()
            if low == tlow:
                return term
            if (
                len(low) >= 4
                and len(tlow) >= 4
                and abs(len(low) - len(tlow)) <= 2
                and SequenceMatcher(None, low, tlow).ratio() >= 0.82
            ):
                return term
        return word

    return re.sub(r"[A-Za-z][A-Za-z'\-]*", fix, text)


# ---------------------------------------------------------------------------
# filler removal + spoken forms
# ---------------------------------------------------------------------------


def _spoken_forms(text: str) -> str:
    # email: "wren at example dot com" -> wren@example.com
    text = re.sub(
        r"\b(\w+)\s+(?:at|at the rate)\s+(\w+)\s+dot\s+(com|org|net|in|io|co)\b",
        r"\1@\2.\3",
        text,
        flags=re.IGNORECASE,
    )

    # percent: "twenty five percent" / "25 percent" -> 25%
    def pct(m: re.Match[str]) -> str:
        raw = m.group(1).lower()
        if raw.isdigit():
            return f"{raw}%"
        total = 0
        for w in raw.split():
            total += _NUMBER_WORDS.get(w, 0)
        return f"{total}%" if total else m.group(0)

    text = re.sub(
        r"\b(\d+(?:\.\d+)?|(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:\s+\w+)?|ten|twenty|thirty|forty|fifty)\s+percent\b",
        pct,
        text,
        flags=re.IGNORECASE,
    )
    # developer syntax: "user underscore id", "dash dash fix"
    text = re.sub(r"\b(\w+)\s+underscore\s+(\w+)", r"\1_\2", text, flags=re.IGNORECASE)
    text = re.sub(r"\bdash dash\s+(\w+)", r"--\1", text, flags=re.IGNORECASE)
    # spoken quotes
    text = re.sub(r"\bopen quote\b", '"', text, flags=re.IGNORECASE)
    text = re.sub(r"\bclose quote\b", '"', text, flags=re.IGNORECASE)
    return text


def _remove_fillers(text: str) -> str:
    # discourse phrases anywhere (longest/most specific first)
    for phrase in (
        "you know what i mean",
        "what i meant to say",
        "i meant to say",
        "i mean to say",
        "you know",
        "kind of",
        "sort of",
        "i guess",
    ):
        text = re.sub(r"\b" + re.escape(phrase) + r"\b[,]? ?", "", text, flags=re.IGNORECASE)
    # "i mean" only as a mid-sentence discourse tag, not sentence content
    text = re.sub(r",?\s+i mean\b[,]? ?", " ", text, flags=re.IGNORECASE)
    # Hinglish tags: trailing "samajh gaye" aur medial ", matlab," parenthetical
    text = re.sub(r",?\s*samajh gaye\s*[.?!]?\s*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r",\s*matlab\s*,\s*", ", ", text, flags=re.IGNORECASE)
    text = _norm_ws(text)

    strip_set = _FILLER_WORDS | {
        "so",
        "well",
        "okay",
        "ok",
        "alright",
        "hey",
        "yeah",
        "basically",
        "actually",
        "literally",
        "right",
        "matlab",
        "arey",
        "arre",
        "oye",
    }
    sentences = _sentence_split(text)
    cleaned_sentences: list[str] = []
    for sent in sentences:
        tokens = sent.split()
        # strip leading filler tokens while real content remains
        while len(tokens) > 1:
            core = re.sub(r"[^a-z']", "", tokens[0].lower())
            if core in strip_set:
                tokens = tokens[1:]
            else:
                break
        s = " ".join(tokens)
        if s:
            s = s[0].upper() + s[1:]
        cleaned_sentences.append(s)
    text = " ".join(s for s in cleaned_sentences if s)

    # hesitation tokens anywhere + discourse "like" ("wanted to like follow")
    tokens = text.split()
    kept: list[str] = []
    prev = ""
    for tok in tokens:
        core = re.sub(r"[^a-z']", "", tok.lower())
        if core in _FILLER_WORDS:
            continue
        if core == "like" and prev.lower().strip(",") in {
            "to",
            "just",
            "so",
            "really",
            "and",
            "but",
            "then",
        }:
            continue
        kept.append(tok)
        prev = tok
    text = " ".join(kept)
    # duplicated words from false starts: "the the meeting"
    prev_text = None
    while prev_text != text:
        prev_text = text
        text = re.sub(r"\b(\w+)\s+\1\b", r"\1", text, flags=re.IGNORECASE)
    return text


# ---------------------------------------------------------------------------
# list formatting ("one ... two ... three ...")
# ---------------------------------------------------------------------------

_LIST_MARKERS = {
    "one": ("one", "two", "three", "four", "five"),
    "first": ("first", "second", "third", "fourth", "fifth"),
}


def _format_list(text: str) -> str | None:
    words = text.split()
    lowered = [re.sub(r"[^a-z]", "", w.lower()) for w in words]
    for sequence in _LIST_MARKERS.values():
        positions: list[tuple[int, str]] = []
        expected = 0
        for i, w in enumerate(lowered):
            if expected < len(sequence) and w == sequence[expected]:
                positions.append((i, w))
                expected += 1
        if len(positions) >= 3:
            intro_words = words[: positions[0][0]]
            intro = " ".join(intro_words).rstrip(" ,:")
            items: list[str] = []
            for idx, (pos, _marker) in enumerate(positions):
                end = positions[idx + 1][0] if idx + 1 < len(positions) else len(words)
                item = " ".join(words[pos + 1 : end]).strip(" ,;")
                item = re.sub(r"^(and|also)\s+", "", item, flags=re.IGNORECASE).strip()
                if item:
                    items.append(item[0].upper() + item[1:] if len(item) > 1 else item.upper())
            if len(items) >= 3:
                lines = []
                if intro:
                    lines.append(intro[0].upper() + intro[1:] + ":")
                lines += [f"{n}. {item}" for n, item in enumerate(items, 1)]
                return "\n".join(lines)
    return None


# ---------------------------------------------------------------------------
# main cleanup
# ---------------------------------------------------------------------------


def clean_transcript(
    raw: str,
    *,
    vocabulary: Iterable[str] | None = None,
    preserve_exact: bool = False,
    context: str = "",
) -> dict[str, Any]:
    """Clean one raw dictation. Returns {ok, text, empty, mode, raw}.

    Modes: "exact" (preserve wording), "local" (deterministic cleanup),
    "empty" when nothing but filler was said.
    """
    raw_text = raw or ""
    if preserve_exact:
        text = raw_text.strip()
        return {
            "ok": True,
            "text": text,
            "empty": not text,
            "mode": "exact" if text else "empty",
            "raw": raw_text,
            "preserve_exact": True,
        }

    # spoken paragraph breaks survive as structure
    paragraphs = re.split(r"\bnew paragraph\b", raw_text, flags=re.IGNORECASE)
    cleaned_paras: list[str] = []
    for para in paragraphs:
        lines = re.split(r"\bnew line\b", para, flags=re.IGNORECASE)
        cleaned_lines = []
        for line in lines:
            cleaned = _clean_one(line, vocabulary=vocabulary, context=context)
            if cleaned:
                cleaned_lines.append(cleaned)
        if cleaned_lines:
            cleaned_paras.append("\n".join(cleaned_lines))
    text = "\n\n".join(cleaned_paras)
    if not text or not re.search(r"[A-Za-z0-9]", text):
        return {"ok": True, "text": "", "empty": True, "mode": "empty", "raw": raw_text}
    return {"ok": True, "text": text, "empty": False, "mode": "local", "raw": raw_text}


def _clean_one(
    raw: str,
    *,
    vocabulary: Iterable[str] | None = None,
    context: str = "",
) -> str:
    text = _norm_ws(raw)
    if not text:
        return ""
    text = _handle_self_corrections(text)
    # filler-only dictation ("um uh so yeah") cleans to nothing; a lone
    # content word ("yes", "yeah") is real speech and survives below.
    _cores = [re.sub(r"[^a-z']", "", w.lower()) for w in text.split()]
    _cores = [c for c in _cores if c]
    _fillerish = _FILLER_WORDS | {
        "so",
        "well",
        "okay",
        "ok",
        "alright",
        "yeah",
        "basically",
        "actually",
        "literally",
        "right",
        "hey",
        "matlab",
        "arey",
        "arre",
        "oye",
        "like",
        "you",
        "know",
    }
    if len(_cores) > 1 and all(c in _fillerish for c in _cores):
        return ""
    text = _spoken_forms(text)
    text = _remove_fillers(text)
    terms = _vocabulary_terms(vocabulary, context)
    text = _apply_vocabulary(text, terms)
    # filler-only check: nothing alphanumeric left, or only filler words
    words = [re.sub(r"[^a-z']", "", w.lower()) for w in text.split()]
    words = [w for w in words if w]
    if not words or all(w in _FILLER_WORDS for w in words):
        return ""
    listed = _format_list(text)
    if listed:
        return listed
    # punctuation hygiene
    text = re.sub(r"\s+([.,!?;:])", r"\1", text)
    text = re.sub(r"\bi\b", "I", text)
    text = _capitalize_sentences(text)
    # question shape?
    if re.match(
        r"(can|could|would|will|what|when|where|why|how|is|are|do|does|did)\b", text, re.IGNORECASE
    ):
        if not text.endswith("?"):
            text = text.rstrip(".!") + "?"
        return text
    if text[-1] not in ".!?":
        text += "."
    return text


# ---------------------------------------------------------------------------
# Edit Mode: transform selected text from a spoken instruction
# ---------------------------------------------------------------------------

_CONTRACTIONS = {
    "don't": "do not",
    "can't": "cannot",
    "won't": "will not",
    "it's": "it is",
    "i'm": "I am",
    "we're": "we are",
    "you're": "you are",
    "i'll": "I will",
    "we'll": "we will",
    "doesn't": "does not",
    "didn't": "did not",
    "isn't": "is not",
    "aren't": "are not",
}


def edit_transcript(
    selected_text: str,
    instruction: str,
    *,
    vocabulary: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Rewrite `selected_text` per a spoken edit instruction (deterministic)."""
    text = (selected_text or "").strip()
    cmd = (instruction or "").lower()
    if not text:
        return {"ok": True, "text": "", "empty": True, "mode": "edit"}
    cleaned = clean_transcript(text, vocabulary=vocabulary)["text"]

    def sentences(source: str) -> list[str]:
        return _sentence_split(_norm_ws(source).rstrip("."))

    if any(w in cmd for w in ("bullet", "bullets", "list")):
        items = []
        source = _norm_ws(text)
        if "." not in source and "," in source:
            chunks = re.split(r",|\s+and\s+", source)
        else:
            chunks = re.split(r"[.;\n]+", source)
        for chunk in chunks:
            chunk = chunk.strip(" ,")
            if chunk and chunk.lower() not in _FILLER_WORDS:
                items.append("- " + chunk[0].upper() + chunk[1:])
        out = "\n".join(items) or cleaned
        return {"ok": True, "text": out, "empty": not out, "mode": "edit"}
    if any(w in cmd for w in ("shorter", "short", "brief", "concise", "summar")):
        sents = sentences(cleaned)
        if "summar" in cmd:
            out = sents[0] + "." if sents else cleaned
            if out and not out.endswith("."):
                out += "."
            return {"ok": True, "text": out, "empty": not out, "mode": "edit"}
        # shorter: first + last sentence, filler already removed
        if len(sents) <= 2:
            out = cleaned
        else:
            out = sents[0].rstrip(".") + ". " + sents[-1].rstrip(".") + "."
        return {"ok": True, "text": out, "empty": not out, "mode": "edit"}
    if any(w in cmd for w in ("longer", "expand", "detail", "elaborate")):
        sents = sentences(cleaned)
        out = "\n\n".join(s.rstrip(".") + "." for s in sents) or cleaned
        return {"ok": True, "text": out, "empty": not out, "mode": "edit"}
    if any(w in cmd for w in ("formal", "professional")):
        out = cleaned
        for short, long_form in _CONTRACTIONS.items():
            out = re.sub(r"\b" + re.escape(short) + r"\b", long_form, out, flags=re.IGNORECASE)
        out = re.sub(r"^Yeah\b", "Yes", out)
        out = re.sub(r"\bthanks\b", "Thank you", out, flags=re.IGNORECASE)
        return {"ok": True, "text": out, "empty": not out, "mode": "edit"}
    if any(w in cmd for w in ("friendl", "polite", "nicer")):
        out = cleaned
        if re.match(r"(send|give|tell|share|forward)\b", out, re.IGNORECASE):
            out = "Please " + out[0].lower() + out[1:]
        return {"ok": True, "text": out, "empty": not out, "mode": "edit"}
    if any(w in cmd for w in ("heading", "title")):
        first = sentences(cleaned)[0] if sentences(cleaned) else cleaned
        out = first.rstrip(".").title()
        return {"ok": True, "text": out, "empty": not out, "mode": "edit"}
    # default: clean/fix grammar
    return {"ok": True, "text": cleaned, "empty": not cleaned, "mode": "edit"}


# ---------------------------------------------------------------------------
# Voice routing + macros (spoken command vs dictation)
# ---------------------------------------------------------------------------

_VERB = r"(?:type|write|paste|put|send|enter|search(?:\s+for)?|google)"
_LEADING_ROUTE = re.compile(
    r"^(?:please\s+)?"
    + _VERB
    + r"(?:\s+(?:this|that|it|the following))?(?:\s+(?:thing|text|message))?"
    r"\s+(?:in|into|on|to|inside)\s+(?:the\s+)?([\w .+&'-]{2,40}?)\s*[,:;-]\s*(.+)$",
    re.IGNORECASE,
)
_TRAILING_ROUTE = re.compile(
    r"^(.+?)(?:\s*[,.;:]\s*|\s+)(?:and\s+)?(?:then\s+)?"
    + _VERB
    + r"(?:\s+(?:this|that|it))?\s+(?:in|into|on|to)\s+(?:the\s+)?([\w .+&'-]{2,40})[.!?]*$",
    re.IGNORECASE,
)
_GOOGLE_ROUTE = re.compile(
    r"^(?:please\s+)?(?:search\s+google\s+for|google\s+search\s+for|google\s+for|google)\s+(.+)$",
    re.IGNORECASE,
)


def _normalize_macro_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def parse_macros(text: str) -> dict[str, str]:
    """Parse 'spoken command => replacement text' lines."""
    macros: dict[str, str] = {}
    for line in (text or "").splitlines():
        if not line.strip():
            continue
        command, sep, payload = line.partition("=>")
        key = _normalize_macro_key(command)
        if not sep or not key or not payload.strip():
            raise ValueError("Each voice macro needs 'command => replacement'.")
        if key in macros:
            raise ValueError("Voice macro commands must be unique.")
        macros[key] = payload.strip().replace("\\n", "\n")
    return macros


def split_submit(text: str) -> tuple[str, bool]:
    """Trailing 'press enter' becomes a real submit, text stays clean."""
    m = re.search(r"(?:^|[\s,.;:])(?:and\s+)?press\s+enter[.!?\s]*$", text or "", re.IGNORECASE)
    if m:
        return text[: m.start()].rstrip(" ,.;:"), True
    return text, False


def route_dictation(
    text: str,
    *,
    macros: str | Mapping[str, str] = "",
    known_apps: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Classify one transcript: macro / google_search / app_route / dictate."""
    raw = (text or "").strip()
    macro_map: Mapping[str, str] = {}
    if isinstance(macros, Mapping):
        macro_map = {_normalize_macro_key(k): v for k, v in macros.items()}
    elif macros:
        try:
            macro_map = parse_macros(macros)
        except ValueError:
            macro_map = {}
    hit = macro_map.get(_normalize_macro_key(raw))
    if hit is not None:
        return {"ok": True, "kind": "macro", "text": hit, "submit": False}

    body, submit = split_submit(raw)
    clean_body = _norm_ws(body)

    m = _GOOGLE_ROUTE.match(clean_body)
    if m and "google" in clean_body.lower():
        query = m.group(1).strip(" .!?")
        if query:
            return {
                "ok": True,
                "kind": "google_search",
                "query": query,
                "text": query,
                "submit": submit,
            }

    known = {a.lower() for a in (known_apps or KNOWN_ROUTE_APPS)}
    # payload-first with a known app last: "type meeting at five in whatsapp"
    known_alt = "|".join(re.escape(a) for a in sorted(known, key=len, reverse=True))
    m = re.match(
        r"^(?:please\s+)?" + _VERB + r"\s+(.+?)\s+(?:in|into|on|to)\s+(" + known_alt + r")[.!?]*$",
        clean_body,
        re.IGNORECASE,
    )
    if m:
        payload = m.group(1).strip(" \"',;:")
        target = m.group(2).strip().lower()
        if payload:
            return {
                "ok": True,
                "kind": "app_route",
                "text": payload,
                "target_app": target,
                "submit": submit,
                "terminal": target in TERMINAL_APPS,
            }
    for pattern, text_group, app_group in (
        (_LEADING_ROUTE, 2, 1),
        (_TRAILING_ROUTE, 1, 2),
    ):
        m = pattern.match(clean_body)
        if not m:
            continue
        payload = m.group(text_group).strip(" \"',;:")
        target = m.group(app_group).strip().lower()
        if not payload:
            continue
        if target.endswith(" app"):
            target = target[:-4].strip()
        # the unseparated form ("type hello in whatsapp") is only a route
        # when the target really is a known app
        leading_ok = pattern is _LEADING_ROUTE
        if target in known or leading_ok:
            return {
                "ok": True,
                "kind": "app_route",
                "text": payload,
                "target_app": target,
                "submit": submit,
                "terminal": target in TERMINAL_APPS,
            }
    return {"ok": True, "kind": "dictate", "text": body, "submit": submit}


# ---------------------------------------------------------------------------
# local voice config + bounded run history (no audio, clearable)
# ---------------------------------------------------------------------------

DEFAULT_VOICE_CONFIG: dict[str, Any] = {
    "vocabulary": [],
    "preserve_exact": False,
    "macros": "",
}


class VoiceStore:
    """Local JSON store beside the Victus DB (data/ is git-ignored)."""

    def __init__(self, db_path: str):
        base = Path(db_path).parent if db_path else Path(".")
        self.config_path = base / "voice_config.json"
        self.history_path = base / "voice_history.json"

    # -- config -------------------------------------------------------------
    def load_config(self) -> dict[str, Any]:
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                merged = dict(DEFAULT_VOICE_CONFIG)
                merged.update(data)
                return merged
        except Exception:
            pass
        return dict(DEFAULT_VOICE_CONFIG)

    def save_config(self, patch: Mapping[str, Any]) -> dict[str, Any]:
        cur = self.load_config()
        for key in DEFAULT_VOICE_CONFIG:
            if key in (patch or {}):
                cur[key] = patch[key]
        if "vocabulary" in cur:
            vocab = []
            for term in cur.get("vocabulary") or []:
                t = str(term).strip()
                if t and t not in vocab:
                    vocab.append(t)
            cur["vocabulary"] = vocab
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(
            json.dumps(cur, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        return cur

    # -- history ------------------------------------------------------------
    def _load_history(self) -> list[dict[str, Any]]:
        try:
            data = json.loads(self.history_path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def record(self, entry: Mapping[str, Any], *, cap: int = 500) -> dict[str, Any]:
        item = {
            "at": now(),
            "mode": str(entry.get("mode", "local")),
            "raw": str(entry.get("raw", ""))[:2000],
            "text": str(entry.get("text", ""))[:2000],
        }
        if entry.get("instruction"):
            item["instruction"] = str(entry["instruction"])[:200]
        items = self._load_history()
        items.append(item)
        items = items[-cap:]
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        self.history_path.write_text(
            json.dumps(items, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        return item

    def list_history(self, limit: int = 20) -> list[dict[str, Any]]:
        items = self._load_history()
        return list(reversed(items[-max(1, limit) :]))

    def clear_history(self) -> dict[str, Any]:
        try:
            self.history_path.write_text("[]\n", encoding="utf-8")
        except Exception:
            pass
        return {"ok": True, "cleared": True}

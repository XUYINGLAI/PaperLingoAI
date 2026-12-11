"""Detect standalone labels before sending paper blocks for translation."""
import re

PREFIX = re.compile(r"^(?:scheme|fig(?:ure)?|table)\.?\s+[A-Z]?\d+[a-z]?\s*[.:]?\s*", re.I)
WORD = re.compile(r"[A-Za-z]+(?:[-'][A-Za-z]+)*")
AUX = re.compile(r"\b(?:am|is|are|was|were|becomes?|has|have|had|does|do|did|can|could|will|would|may|might|must|should)\b", re.I)
LABEL_NOUN = re.compile(
    r"\b(?:crystals?|autocatalysis|enantiomorphs?|polymorphs?|structures?|"
    r"concentrations?|temperatures?|pressures?|yields?|spectra|spectrum|"
    r"photolysis|equilibrium|sulfate|glycine|architecture|parameters?|dataset|data|results?|analysis|compound|compounds|rate|rates)\b", re.I
)
VERB = re.compile(r"\b(?:triggers?|shows?|increases?|decreases?|reacts?|forms?|"
                  r"remains?|occurs?|yields?|grows?|changes?|failed|worked|rose|fell)\b", re.I)


def is_label_fragment(text: str) -> bool:
    value = PREFIX.sub("", (text or "").strip())
    words = WORD.findall(value)
    if not words:
        return not any(c.isalpha() for c in value)
    if AUX.search(value) or value.endswith(("?", "!")):
        return False
    # Pronoun subjects and ordinary finite verbs also occur in very short prose.
    if re.match(r"^(?:we|they|it|these|this|he|she|I)\b", value, re.I):
        return False
    if len(words) > 1 and VERB.search(" ".join(words[1:])):
        return False
    predicate_text = re.sub(r"\b(?:left|right)[- ]handed\b|\bcomposed of\b", "", value, flags=re.I)
    if re.search(r"\b[a-z]{3,}ed\b(?!\s+by\b)", predicate_text, re.I):
        return False
    if re.match(r"^(?:consider|let|note|assume|see|observe|compare|stop|wait)\b", value, re.I):
        return False
    if len(words) == 1 or all(len(w) <= 2 or w.isupper() for w in words):
        return True
    if re.match(r"^(?:up to|at most|at least)\s*[<>~=]?\s*\d", value, re.I):
        return True
    # Nominal scientific labels can end in a number or a parenthesised symbol.
    # A full stop alone (including the one after a figure number) is inconclusive.
    bare = re.sub(r"\([^()]*\)\s*[.]?$", "", value).strip().rstrip(".")
    tail = WORD.findall(bare)
    if not tail:
        return True
    possible_verbs = [w for w in tail[1:-1] if w.lower().endswith("s") and not LABEL_NOUN.fullmatch(w)]
    if len(words) <= 24 and not possible_verbs and LABEL_NOUN.fullmatch(tail[-1]):
        return True
    if len(words) <= 14 and re.fullmatch(r"[A-Za-z0-9\s().,+*/=<>%\-]+", value):
        return bool(re.search(r"[0-9=<>%]", value)) and all(len(w) < 4 or any(c.isupper() for c in w[1:]) for w in words)
    return False

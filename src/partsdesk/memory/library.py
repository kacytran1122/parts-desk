"""What official sources say about parts and their papers: short, in our own words, each with its link.

`find` picks the passage whose words fit one of our own sentences best (TF-IDF and cosine similarity). It runs here,
without a language model or an outside service. Text from a photo never searches the library.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import pairwise

from partsdesk.rules import FAA_NOTICE_URL, NOTICE_DESCRIPTION

FAA_NOTICE = "FAA notice 2023-AAE-EHL-20230801-713"
FORM, FORM_URL = "FAA Form 8130-3", "https://www.faa.gov/documentlibrary/media/form/8130-3.pdf"
MARKING = "https://www.ecfr.gov/current/title-14/chapter-I/subchapter-C/part-45/subpart-B/section-45.15"
MIN_SIMILARITY = 0.14  # a sentence that a passage is about reaches 0.16 or more, any other 0.09 or less
STOP_WORDS = frozenset({  # only words of three letters or more; shorter ones are never looked at
    "about", "all", "and", "another", "any", "are", "been", "but", "can", "cannot", "check", "could", "does", "each",
    "every", "for", "from", "give", "gives", "has", "have", "here", "into", "its", "itself", "more", "not", "one",
    "only", "other", "own", "right", "say", "says", "shows", "than", "that", "the", "their", "them", "then", "there",
    "these", "this", "those", "two", "was", "were", "what", "when", "where", "which", "who", "with", "you", "your"
})


@dataclass(frozen=True)
class Passage:
    id: str
    title: str
    text: str
    source: str
    url: str


# Checked against the sources on 24 December 2026. docs/technical-plan.md says how.
PASSAGES = (
    Passage("serial-number", "A critical part has its own serial number",
            "The manufacturer must mark every critical part with a serial number, or an equivalent, that is unique to "
            "that part.", "14 CFR 45.15(c)", MARKING),
    Passage("part-number", "The part number is marked on the part",
            "Makers of replacement articles under an FAA approval (PMA or TSO) must mark the part number on them, "
            "permanently and legibly.", "14 CFR 45.15(a) and (b)", MARKING),
    Passage("missing-section", "This section belongs in the certificate's footer",
            "The FAA's own form has the User/Installer Responsibilities in its footer. They say what whoever installs "
            "the part still has to check.", FORM, FORM_URL),
    Passage("short-description", "Block 7 was too short on the falsified certificates",
            "Their block 7 described the part only as “Bushing”. The correct description is "
            f"“{NOTICE_DESCRIPTION}”.", FAA_NOTICE, FAA_NOTICE_URL),
    Passage("ask-issuer", "Ask the issuer whether the certificate is genuine",
            "EASA recommends to contact the approved organisation named on the form. If the form did not come from "
            "there, keep the part apart so that nobody installs it.", "EASA, parts distributed by AOG Technics",
            "https://www.easa.europa.eu/en/domains/aircraft-products/suspected-unapproved-parts/"
            "aircraft-parts-distributed-aog-technics"),
    Passage("data-plate", "A data plate counts as a document",
            "The rule against falsified records also covers data plates and marked parts. Nobody may alter one to "
            "deceive.", "14 CFR 3.401 and 3.403",
            "https://www.ecfr.gov/current/title-14/chapter-I/subchapter-A/part-3/subpart-D/section-3.403"),
    Passage("no-permission", "A certificate alone does not permit anybody to install a part",
            "The form itself says that it does not automatically give authority to install the part.", FORM, FORM_URL),
)

Weights = Mapping[str, float]


def _terms(text: str) -> Counter[str]:
    """Word stems and pairs of neighbours, because "part number" says more than "part" and "number"."""
    words = [word for word in re.findall(r"[a-z]{3,}", text.lower()) if word not in STOP_WORDS]
    stems = [re.sub(r"(?<=\w{4})(?:ed|ing|s)$", "", word)[:6] for word in words]
    return Counter([*stems, *(f"{first} {second}" for first, second in pairwise(stems))])


def _weigh(terms: Counter[str], rarity: Weights, unknown: float) -> Weights:
    """Rare terms weigh more. The weights of one text have length 1, so long texts have no advantage."""
    weights = {term: count * rarity.get(term, unknown) for term, count in terms.items()}
    length = math.hypot(*weights.values()) or 1.0
    return {term: weight / length for term, weight in weights.items()}


_CONTENTS = [_terms(f"{passage.title}. {passage.text}") for passage in PASSAGES]
_UNKNOWN = math.log(1 + len(PASSAGES))
_RARITY = {term: math.log(1 + len(PASSAGES) / sum(term in terms for terms in _CONTENTS))
           for terms in _CONTENTS for term in terms}
_INDEX = [_weigh(terms, _RARITY, _UNKNOWN) for terms in _CONTENTS]


def find(sentence: str) -> Passage | None:
    """The passage that fits best, or None when no passage is about this."""
    wanted = _weigh(_terms(sentence), _RARITY, _UNKNOWN)
    scores = [sum(weight * content.get(term, 0.0) for term, weight in wanted.items()) for content in _INDEX]
    best = max(range(len(PASSAGES)), key=scores.__getitem__)
    return PASSAGES[best] if scores[best] >= MIN_SIMILARITY else None

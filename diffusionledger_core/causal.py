"""Causal responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Sequence


_CAUSAL_ACTOR = (
    r"\b(?:ai|artificial\s+intelligence|automation|models?|systems?|tools?|"
    r"usage|adoption|interventions?|technolog(?:y|ies))\b"
)


_OUTCOME_QUALIFIER = (
    r"(?:actual|annual|claimed|customer|buyer|business|operational|financial|"
    r"workflow|service|product|market|measured|observed|reported|reduced|"
    r"increased|decreased|improved|worsened|lower|higher|declining|growing)"
)


_OUTCOME_NOUN = (
    r"(?:outcomes?|changes?|improvements?|reductions?|increases?|decreases?|"
    r"gains?|benefits?|results?|effects?|impacts?|savings?|value|performance|"
    r"productivity|efficiency|throughput|quality|delays?|demand|sales|revenue|"
    r"costs?|conversions?|churn|attrition|retention|satisfaction|engagement|"
    r"acquisition|success|backlogs?|wait(?:ing)?\s+times?|cycle\s+times?)"
)


_PROVENANCE_ARTIFACT = (
    r"(?:data|datasets?|inputs?|fields?|metrics?|measures?|measurements?|"
    r"reports?|reporting|records?|files?|estimates?|forecasts?|figures?|"
    r"numbers?|tables?|exports?|feeds?|columns?|labels?|analyses|analysis)"
)


_GOVERNED_OUTCOME = (
    rf"\b(?:(?:the|an?|this|that|these|those)\s+)?"
    rf"(?:{_OUTCOME_QUALIFIER}(?:['’]s)?\s+)*{_OUTCOME_NOUN}\b"
    rf"(?!\s+{_PROVENANCE_ARTIFACT}\b)"
)


_CLAIM_AUXILIARY = (
    r"(?:(?:can|could|may|might|must|shall|should|will|would|to|"
    r"is|are|was|were|be|been|being|has|have|had)\s+)*"
)


_CLAIM_ADVERB = (
    r"(?:(?:allegedly|directly|largely|mainly|materially|partially|partly|"
    r"potentially|primarily|reportedly|significantly|solely|substantially)\s+)*"
)


_COPULAR_LINK = (
    r"(?:(?:is|are|was|were|be|been|being|become|becomes|became|remain|"
    r"remains|remained|constitute|constitutes|constituted|represent|"
    r"represents|represented)|(?:act|acts|acted|serve|serves|served)\s+as)"
)


_CAUSAL_NOUN_MODIFIER = (
    r"(?:(?:actual|decisive|direct|key|known|leading|main|major|material|"
    r"primary|principal|root|significant|sole)\s+)*"
)


_ACTIVE_OUTCOME_VERB = (
    r"(?:caus(?:e|es|ed|ing)|driv(?:e|es|ing)|drove|driven|"
    r"deliver(?:s|ed|ing)|generat(?:e|es|ed|ing)|produc(?:e|es|ed|ing)|"
    r"enabl(?:e|es|ed|ing)|boost(?:s|ed|ing)|unlock(?:s|ed|ing)|"
    r"(?<!bond\s)(?<!financial\s)(?<!crop\s)yield(?:s|ed|ing))"
)


_PASSIVE_OUTCOME_VERB = (
    r"(?:caused|driven|delivered|generated|produced|enabled|boosted|"
    r"unlocked|yielded)"
)


_ORIGIN_VERB = r"(?:originat(?:e|es|ed|ing))"


_SOURCE_VERB = r"(?:sourc(?:e|es|ed|ing))"


_DERIVE_VERB = r"(?:deriv(?:e|es|ed|ing))"


_ARISE_VERB = r"(?:arise|arises|arose|arisen|arising)"


_STEM_VERB = r"(?:stem|stems|stemmed|stemming)"


_RESULT_VERB = r"(?:result|results|resulted|resulting)"


_ATTRIBUTE_VERB = (
    r"(?:attribute|attributes|attributed|attributing|attributable)"
)


CAUSAL_ASSERTION_PATTERN = re.compile(
    rf"(?:"
    rf"{_ACTIVE_OUTCOME_VERB}\s+{_GOVERNED_OUTCOME}|"
    rf"{_GOVERNED_OUTCOME}\s+{_CLAIM_AUXILIARY}{_CLAIM_ADVERB}"
    rf"{_PASSIVE_OUTCOME_VERB}\s+by\b|"
    rf"{_COPULAR_LINK}\s+(?:(?:the|an?|one\s+of\s+the)\s+)?"
    rf"{_CAUSAL_NOUN_MODIFIER}(?:causes?\s+(?:of(?!\s+action\b)|behind)|"
    rf"drivers?\s+of|reasons?\s+(?:for|why)|catalysts?\s+for|"
    rf"determinants?\s+of|(?:sources?|origins?)\s+(?:of|for)\s+"
    rf"{_GOVERNED_OUTCOME})|"
    rf"(?:the|an?)\s+{_CAUSAL_NOUN_MODIFIER}"
    rf"(?:causes?\s+of\s+{_GOVERNED_OUTCOME}|"
    rf"(?:sources?|origins?)\s+(?:of|for)\s+{_GOVERNED_OUTCOME})\s+"
    rf"(?:is|are|was|were|remains?|became|lies?|rests?)\s+"
    rf"(?:in\s+|with\s+)?{_CAUSAL_ACTOR}|"
    rf"{_GOVERNED_OUTCOME}(?:['’]s|['’])\s+"
    rf"(?:causes?|sources?|origins?)\s+"
    rf"(?:is|are|was|were|remains?|became|lies?|rests?)\s+"
    rf"(?:in\s+|with\s+)?{_CAUSAL_ACTOR}|"
    rf"{_GOVERNED_OUTCOME}\s+(?:has|have|had)\s+(?:its|their|an?)\s+"
    rf"(?:sources?|origins?)\s+(?:in|from)\s+{_CAUSAL_ACTOR}|"
    rf"{_GOVERNED_OUTCOME}\s+(?:has|have|had)\s+{_CAUSAL_ACTOR}\s+as\s+"
    rf"(?:its|their|a|the)\s+(?:sources?|origins?)|"
    rf"{_GOVERNED_OUTCOME}\s+(?:traces?|traced|tracing|owes?|owed|owing)\s+"
    rf"(?:its|their)\s+(?:sources?|origins?)\s+to\s+{_CAUSAL_ACTOR}|"
    rf"{_CAUSAL_ACTOR}(?:['’]s)?\s+causation\s+of\s+{_GOVERNED_OUTCOME}|"
    rf"causation\s+of\s+{_GOVERNED_OUTCOME}\s+by\s+{_CAUSAL_ACTOR}|"
    rf"{_CAUSAL_ACTOR}(?:['’]s)?\s+(?:origination|sourcing)\s+of\s+"
    rf"{_GOVERNED_OUTCOME}|"
    rf"\b(?:origination|sourcing)\s+of\s+{_GOVERNED_OUTCOME}\s+"
    rf"(?:by|from|in)\s+{_CAUSAL_ACTOR}|"
    rf"\bcausal\s+(?:effect|impact|influence)\s+(?:on|over)\b|"
    rf"\bcausal\s+(?:connection|link|relationship)\s+between\b|"
    rf"\bcausal\s+role\s+in\b|"
    rf"\bcausally\s+(?:connected|linked|related)\s+to\b|"
    rf"{_GOVERNED_OUTCOME}\s+{_CLAIM_AUXILIARY}{_CLAIM_ADVERB}"
    rf"{_ORIGIN_VERB}\s+(?:from|in)\s+{_CAUSAL_ACTOR}|"
    rf"{_CAUSAL_ACTOR}\s+{_CLAIM_AUXILIARY}{_CLAIM_ADVERB}"
    rf"{_ORIGIN_VERB}\s+{_GOVERNED_OUTCOME}|"
    rf"{_GOVERNED_OUTCOME}\s+{_CLAIM_AUXILIARY}{_CLAIM_ADVERB}"
    rf"originated\s+by\s+{_CAUSAL_ACTOR}|"
    rf"(?:from|in)\s+{_CAUSAL_ACTOR}\s+{_CLAIM_AUXILIARY}"
    rf"{_CLAIM_ADVERB}{_ORIGIN_VERB}\s+{_GOVERNED_OUTCOME}|"
    rf"{_GOVERNED_OUTCOME}\s+{_CLAIM_AUXILIARY}{_CLAIM_ADVERB}"
    rf"{_SOURCE_VERB}\s+(?:from|in)\s+{_CAUSAL_ACTOR}|"
    rf"{_CAUSAL_ACTOR}\s+{_CLAIM_AUXILIARY}{_CLAIM_ADVERB}"
    rf"{_SOURCE_VERB}\s+{_GOVERNED_OUTCOME}|"
    rf"{_GOVERNED_OUTCOME}\s+{_CLAIM_AUXILIARY}{_CLAIM_ADVERB}"
    rf"sourced\s+by\s+{_CAUSAL_ACTOR}|"
    rf"{_GOVERNED_OUTCOME}\s+{_CLAIM_AUXILIARY}{_CLAIM_ADVERB}"
    rf"{_DERIVE_VERB}\s+from\s+{_CAUSAL_ACTOR}|"
    rf"{_CAUSAL_ACTOR}\s+{_CLAIM_AUXILIARY}{_CLAIM_ADVERB}"
    rf"{_DERIVE_VERB}\s+{_GOVERNED_OUTCOME}|"
    rf"{_GOVERNED_OUTCOME}\s+{_CLAIM_AUXILIARY}{_CLAIM_ADVERB}"
    rf"derived\s+by\s+{_CAUSAL_ACTOR}|"
    rf"\bderivation\s+of\s+{_GOVERNED_OUTCOME}\s+from\s+{_CAUSAL_ACTOR}|"
    rf"{_GOVERNED_OUTCOME}\s+{_CLAIM_AUXILIARY}{_CLAIM_ADVERB}"
    rf"{_ARISE_VERB}\s+(?:from|out\s+of)\b|"
    rf"{_GOVERNED_OUTCOME}\s+{_CLAIM_AUXILIARY}{_CLAIM_ADVERB}"
    rf"{_STEM_VERB}\s+from\b|"
    rf"{_GOVERNED_OUTCOME}\s+{_CLAIM_AUXILIARY}{_CLAIM_ADVERB}"
    rf"{_RESULT_VERB}\s+from\b|"
    rf"{_RESULT_VERB}\s+in\s+{_GOVERNED_OUTCOME}|"
    rf"(?:lead|leads|leading|led)\s+to\s+{_GOVERNED_OUTCOME}|"
    rf"translat(?:e|es|ed|ing)\s+into\s+{_GOVERNED_OUTCOME}|"
    rf"(?:give|gives|gave|given|giving)\s+rise\s+to\s+{_GOVERNED_OUTCOME}|"
    rf"{_GOVERNED_OUTCOME}\s+{_CLAIM_AUXILIARY}{_CLAIM_ADVERB}"
    rf"{_ATTRIBUTE_VERB}\s+to\s+{_CAUSAL_ACTOR}|"
    rf"\battribut(?:e|es|ed|ing)\s+{_GOVERNED_OUTCOME}\s+to\s+"
    rf"{_CAUSAL_ACTOR}|"
    rf"\battribution\s+of\s+{_GOVERNED_OUTCOME}\s+to\s+{_CAUSAL_ACTOR}|"
    rf"{_GOVERNED_OUTCOME}\s+attribution\s+to\s+{_CAUSAL_ACTOR}|"
    rf"{_GOVERNED_OUTCOME}\s+{_COPULAR_LINK}\s+(?:(?:the|an?)\s+)?"
    rf"(?:direct\s+)?(?:result|effect|impact|consequence|product)\s+of\s+"
    rf"{_CAUSAL_ACTOR}|"
    rf"\b(?:responsible|accountable)\s+for\s+{_GOVERNED_OUTCOME}|"
    rf"{_CAUSAL_ACTOR}(?:['’]s)?\s+(?:responsibility|accountability)\s+for\s+"
    rf"{_GOVERNED_OUTCOME}|"
    rf"{_CAUSAL_ACTOR}\s+(?:accepts?|assumes?|bears?|has|had|holds?|takes?|"
    rf"took)\s+(?:the\s+)?(?:causal\s+)?(?:responsibility|accountability)\s+"
    rf"for\s+{_GOVERNED_OUTCOME}|"
    rf"\b(?:responsibility|accountability)\s+for\s+{_GOVERNED_OUTCOME}\s+"
    rf"(?:lies?|rests?)\s+with\s+{_CAUSAL_ACTOR}|"
    rf"{_GOVERNED_OUTCOME}[^.!?;\r\n]{{0,80}}\s+"
    rf"(?:because(?:\s+of)?|thanks\s+to|due\s+to|owing\s+to)\s+"
    rf"{_CAUSAL_ACTOR}|"
    rf"(?:because(?:\s+of)?|thanks\s+to|due\s+to|owing\s+to)\s+"
    rf"{_CAUSAL_ACTOR}[^.!?;\r\n]{{0,80}}\s+{_GOVERNED_OUTCOME}"
    rf")",
    re.IGNORECASE,
)


MAX_CAUSAL_SCAN_CHARS = 1200


MAX_CAUSAL_TOKENS = 640


MAX_CAUSAL_BRIDGE_TOKENS = 16


MAX_OUTCOME_QUALIFIERS = 4


_CAUSAL_TOKEN_PATTERN = re.compile(
    r"[a-z]+(?:['’](?:[a-z]+)?)?|[.!?;:\r\n]+",
    re.IGNORECASE,
)


_CAUSAL_BOUNDARY = "\0"


_CAUSAL_POSSESSIVE = "\1"


_CAUSAL_CONTRACTIONS = {
    "can't": ("can", "not"),
    "cannot": ("can", "not"),
    "couldn't": ("could", "not"),
    "didn't": ("did", "not"),
    "doesn't": ("does", "not"),
    "don't": ("do", "not"),
    "hadn't": ("had", "not"),
    "hasn't": ("has", "not"),
    "haven't": ("have", "not"),
    "isn't": ("is", "not"),
    "mightn't": ("might", "not"),
    "mustn't": ("must", "not"),
    "shan't": ("shall", "not"),
    "shouldn't": ("should", "not"),
    "wasn't": ("was", "not"),
    "weren't": ("were", "not"),
    "won't": ("will", "not"),
    "wouldn't": ("would", "not"),
}


_CAUSAL_AUXILIARIES = {
    "am",
    "are",
    "be",
    "been",
    "being",
    "can",
    "could",
    "did",
    "do",
    "does",
    "had",
    "has",
    "have",
    "is",
    "may",
    "might",
    "must",
    "ought",
    "shall",
    "should",
    "to",
    "was",
    "were",
    "will",
    "would",
}


_NON_LY_ADVERBS = {
    "again",
    "already",
    "also",
    "always",
    "even",
    "ever",
    "frequently",
    "just",
    "never",
    "no",
    "not",
    "now",
    "often",
    "only",
    "perhaps",
    "possibly",
    "quite",
    "rarely",
    "sometimes",
    "still",
    "then",
    "usually",
    "yet",
}


_ACTOR_WORDS = {
    "adoption",
    "ai",
    "automation",
    "intervention",
    "interventions",
    "model",
    "models",
    "system",
    "systems",
    "technology",
    "technologies",
    "tool",
    "tools",
    "usage",
}


_OUTCOME_DETERMINERS = {"a", "an", "that", "the", "these", "this", "those"}


_OUTCOME_QUALIFIERS = {
    "actual",
    "annual",
    "business",
    "buyer",
    "claimed",
    "customer",
    "decreased",
    "declining",
    "financial",
    "growing",
    "higher",
    "improved",
    "increased",
    "lower",
    "market",
    "measured",
    "observed",
    "operational",
    "product",
    "reduced",
    "reported",
    "service",
    "workflow",
    "worsened",
}


_OUTCOME_WORDS = {
    "acquisition",
    "attrition",
    "backlog",
    "backlogs",
    "benefit",
    "benefits",
    "change",
    "changes",
    "churn",
    "conversion",
    "conversions",
    "cost",
    "costs",
    "decrease",
    "decreases",
    "delay",
    "delays",
    "demand",
    "effect",
    "effects",
    "efficiency",
    "engagement",
    "gain",
    "gains",
    "impact",
    "impacts",
    "improvement",
    "improvements",
    "increase",
    "increases",
    "outcome",
    "outcomes",
    "performance",
    "productivity",
    "quality",
    "reduction",
    "reductions",
    "result",
    "results",
    "retention",
    "revenue",
    "sale",
    "sales",
    "satisfaction",
    "saving",
    "savings",
    "success",
    "throughput",
    "value",
}


_OUTCOME_COMPOUND_TAILS = {
    "benefit",
    "benefits",
    "change",
    "changes",
    "decrease",
    "decreases",
    "effect",
    "effects",
    "gain",
    "gains",
    "impact",
    "impacts",
    "improvement",
    "improvements",
    "increase",
    "increases",
    "outcome",
    "outcomes",
    "performance",
    "reduction",
    "reductions",
    "saving",
    "savings",
}


_PROVENANCE_WORDS = {
    "analyses",
    "analysis",
    "column",
    "columns",
    "data",
    "dataset",
    "datasets",
    "estimate",
    "estimates",
    "export",
    "exports",
    "feed",
    "feeds",
    "field",
    "fields",
    "figure",
    "figures",
    "file",
    "files",
    "forecast",
    "forecasts",
    "input",
    "inputs",
    "label",
    "labels",
    "measurement",
    "measurements",
    "measure",
    "measures",
    "metric",
    "metrics",
    "number",
    "numbers",
    "record",
    "records",
    "report",
    "reporting",
    "reports",
    "table",
    "tables",
}


_DIRECT_CAUSAL_VERBS = {
    "boost",
    "boosted",
    "boosting",
    "boosts",
    "cause",
    "caused",
    "causes",
    "causing",
    "deliver",
    "delivered",
    "delivering",
    "delivers",
    "drive",
    "driven",
    "drives",
    "driving",
    "drove",
    "enable",
    "enabled",
    "enables",
    "enabling",
    "generate",
    "generated",
    "generates",
    "generating",
    "produce",
    "produced",
    "produces",
    "producing",
    "unlock",
    "unlocked",
    "unlocking",
    "unlocks",
    "yield",
    "yielded",
    "yielding",
    "yields",
}


_PASSIVE_CAUSAL_VERBS = {
    "boosted",
    "caused",
    "delivered",
    "driven",
    "enabled",
    "generated",
    "produced",
    "unlocked",
    "yielded",
}


_ORIGIN_VERBS = {"originate", "originated", "originates", "originating"}


_SOURCE_VERBS = {"source", "sourced", "sources", "sourcing"}


_DERIVE_VERBS = {"derive", "derived", "derives", "deriving"}


_ARISE_VERBS = {"arise", "arisen", "arises", "arising", "arose"}


_STEM_VERBS = {"stem", "stemmed", "stemming", "stems"}


_RESULT_VERBS = {"result", "resulted", "resulting", "results"}


_TRACE_OR_OWE_VERBS = {
    "owe",
    "owed",
    "owes",
    "owing",
    "trace",
    "traced",
    "traces",
    "tracing",
}


_ATTRIBUTE_VERBS = {
    "attributable",
    "attribute",
    "attributed",
    "attributes",
    "attributing",
}


_LEAD_VERBS = {"lead", "leading", "leads", "led"}


_TRANSLATE_VERBS = {"translate", "translated", "translates", "translating"}


_CAUSAL_NOUNS = {
    "catalyst",
    "catalysts",
    "cause",
    "causes",
    "consequence",
    "consequences",
    "determinant",
    "determinants",
    "driver",
    "drivers",
    "effect",
    "effects",
    "impact",
    "impacts",
    "origin",
    "origins",
    "product",
    "products",
    "reason",
    "reasons",
    "result",
    "results",
    "source",
    "sources",
}


_CAUSAL_NOMINALIZATIONS = {
    "attribution",
    "causation",
    "derivation",
    "origination",
    "sourcing",
}


_CAUSAL_NOUN_MODIFIERS = {
    "actual",
    "causal",
    "decisive",
    "direct",
    "key",
    "known",
    "leading",
    "main",
    "major",
    "material",
    "primary",
    "principal",
    "root",
    "significant",
    "sole",
}


_NOUN_LINK_WORDS = {
    "act",
    "acted",
    "acts",
    "as",
    "became",
    "become",
    "becomes",
    "constitute",
    "constituted",
    "constitutes",
    "in",
    "lie",
    "lied",
    "lies",
    "lay",
    "remain",
    "remained",
    "remains",
    "represent",
    "represented",
    "represents",
    "rest",
    "rested",
    "rests",
    "serve",
    "served",
    "serves",
    "the",
    "a",
    "an",
    "with",
}


_RESPONSIBILITY_ACTIONS = {
    "accept",
    "accepted",
    "accepts",
    "assume",
    "assumed",
    "assumes",
    "bear",
    "bears",
    "bore",
    "borne",
    "has",
    "had",
    "hold",
    "holds",
    "take",
    "takes",
    "took",
}


_IDENTITY_LINK_WORDS = {
    "am",
    "are",
    "be",
    "became",
    "become",
    "becomes",
    "been",
    "being",
    "constitute",
    "constituted",
    "constitutes",
    "is",
    "lay",
    "lie",
    "lied",
    "lies",
    "remain",
    "remained",
    "remains",
    "represent",
    "represented",
    "represents",
    "rest",
    "rested",
    "rests",
    "serve",
    "served",
    "serves",
    "was",
    "were",
}


_CAUSAL_EVENT_LINK_WORDS = {
    "appear",
    "appeared",
    "appears",
    "arise",
    "arisen",
    "arises",
    "arising",
    "arose",
    "change",
    "changed",
    "changes",
    "changing",
    "decrease",
    "decreased",
    "decreases",
    "decreasing",
    "exist",
    "existed",
    "exists",
    "happen",
    "happened",
    "happens",
    "increase",
    "increased",
    "increases",
    "increasing",
    "occur",
    "occurred",
    "occurring",
    "occurs",
}


_SOURCE_HEAD_STOP_WORDS = (
    _CAUSAL_AUXILIARIES
    | _OUTCOME_DETERMINERS
    | _IDENTITY_LINK_WORDS
    | {
        "as",
        "at",
        "behind",
        "by",
        "for",
        "from",
        "in",
        "into",
        "of",
        "on",
        "out",
        "over",
        "their",
        "to",
        "under",
        "with",
    }
)


_NON_ATTRIBUTION_COMPLEMENTS = {
    "analysed",
    "analysis",
    "analyzed",
    "discussed",
    "discussion",
    "investigated",
    "investigation",
    "review",
    "reviewed",
    "unclear",
    "undetermined",
    "unknown",
    "unresolved",
}


def _tokenize_causal_text(text: str) -> tuple[list[str], bool]:
    if len(text) > MAX_CAUSAL_SCAN_CHARS:
        return [], True
    tokens: list[str] = []
    normalised = text.casefold().replace("_", " ").replace("-", " ")
    for match in _CAUSAL_TOKEN_PATTERN.finditer(normalised):
        token = match.group(0).replace("’", "'")
        if not token[0].isalpha():
            if not tokens or tokens[-1] != _CAUSAL_BOUNDARY:
                tokens.append(_CAUSAL_BOUNDARY)
        elif token in _CAUSAL_CONTRACTIONS:
            tokens.extend(_CAUSAL_CONTRACTIONS[token])
        else:
            if token.endswith("'s") and len(token) > 2:
                tokens.extend((token[:-2], _CAUSAL_POSSESSIVE))
            elif token.endswith("'") and len(token) > 1:
                tokens.extend((token[:-1], _CAUSAL_POSSESSIVE))
            else:
                tokens.append(token)
        if len(tokens) > MAX_CAUSAL_TOKENS:
            return [], True
    return tokens, False


def _is_attribution_adverb(token: str) -> bool:
    return (
        token in _NON_LY_ADVERBS
        or (len(token) > 2 and token.endswith("ly"))
    )


def _is_auxiliary_bridge(token: str) -> bool:
    return token in _CAUSAL_AUXILIARIES or _is_attribution_adverb(token)


def _bounded_bridge(
    tokens: Sequence[str],
    start: int,
    end: int,
    extra: set[str] | frozenset[str] = frozenset(),
) -> bool:
    return (
        0 <= end - start <= MAX_CAUSAL_BRIDGE_TOKENS
        and all(
            _is_auxiliary_bridge(token) or token in extra
            for token in tokens[start:end]
        )
    )


def _outcome_end(tokens: Sequence[str], start: int) -> int | None:
    index = start
    if index < len(tokens) and tokens[index] in _OUTCOME_DETERMINERS:
        index += 1
    qualifiers = 0
    while (
        index < len(tokens)
        and tokens[index] in _OUTCOME_QUALIFIERS
        and qualifiers < MAX_OUTCOME_QUALIFIERS
    ):
        index += 1
        qualifiers += 1
    if index >= len(tokens):
        return None
    if (
        tokens[index] in {"cycle", "wait", "waiting"}
        and index + 1 < len(tokens)
        and tokens[index + 1] in {"time", "times"}
    ):
        end = index + 2
    elif tokens[index] in _OUTCOME_WORDS:
        end = index + 1
    else:
        return None
    if end < len(tokens) and tokens[end] in _OUTCOME_COMPOUND_TAILS:
        end += 1
    if end < len(tokens) and tokens[end] in _PROVENANCE_WORDS:
        return None
    return end


def _actor_end(tokens: Sequence[str], start: int) -> int | None:
    if start >= len(tokens):
        return None
    if (
        tokens[start] == "artificial"
        and start + 1 < len(tokens)
        and tokens[start + 1] == "intelligence"
    ):
        return start + 2
    if tokens[start] in _ACTOR_WORDS:
        return start + 1
    return None


def _span_maps(
    tokens: Sequence[str],
    matcher: Any,
) -> tuple[dict[int, list[tuple[int, int]]], dict[int, list[tuple[int, int]]]]:
    by_start: dict[int, list[tuple[int, int]]] = {}
    by_end: dict[int, list[tuple[int, int]]] = {}
    for start in range(len(tokens)):
        end = matcher(tokens, start)
        if end is None:
            continue
        span = (start, end)
        by_start.setdefault(start, []).append(span)
        by_end.setdefault(end, []).append(span)
    return by_start, by_end


def _left_linked(
    tokens: Sequence[str],
    spans_by_end: dict[int, list[tuple[int, int]]],
    right: int,
    extra: set[str] | frozenset[str] = frozenset(),
) -> bool:
    first = max(0, right - MAX_CAUSAL_BRIDGE_TOKENS)
    linked = any(
        end in spans_by_end and _bounded_bridge(tokens, end, right, extra)
        for end in range(first, right + 1)
    )
    overflow_start = first
    while overflow_start > 0 and (
        _is_auxiliary_bridge(tokens[overflow_start - 1])
        or tokens[overflow_start - 1] in extra
    ):
        overflow_start -= 1
    bridge_overflow = (
        overflow_start < first
        and right - first == MAX_CAUSAL_BRIDGE_TOKENS
        and _bounded_bridge(tokens, first, right, extra)
        and overflow_start in spans_by_end
    )
    return linked or bridge_overflow


def _right_linked(
    tokens: Sequence[str],
    spans_by_start: dict[int, list[tuple[int, int]]],
    left: int,
    extra: set[str] | frozenset[str] = frozenset(),
) -> bool:
    last = min(len(tokens), left + MAX_CAUSAL_BRIDGE_TOKENS)
    linked = any(
        start in spans_by_start and _bounded_bridge(tokens, left, start, extra)
        for start in range(left, last + 1)
    )
    overflow_end = last
    while overflow_end < len(tokens) and (
        _is_auxiliary_bridge(tokens[overflow_end])
        or tokens[overflow_end] in extra
    ):
        overflow_end += 1
    bridge_overflow = (
        overflow_end > last
        and last - left == MAX_CAUSAL_BRIDGE_TOKENS
        and _bounded_bridge(tokens, left, last, extra)
        and overflow_end in spans_by_start
    )
    return linked or bridge_overflow


def _skip_adverbs(tokens: Sequence[str], start: int) -> int:
    index = start
    limit = min(len(tokens), start + MAX_CAUSAL_BRIDGE_TOKENS)
    while index < limit and _is_attribution_adverb(tokens[index]):
        index += 1
    return index


def _connector_end(
    tokens: Sequence[str],
    start: int,
    connectors: set[tuple[str, ...]],
) -> int | None:
    index = _skip_adverbs(tokens, start)
    for connector in connectors:
        end = index + len(connector)
        if tuple(tokens[index:end]) == connector:
            return end
    return None


def _linked_after_connector(
    tokens: Sequence[str],
    start: int,
    connectors: set[tuple[str, ...]],
    spans_by_start: dict[int, list[tuple[int, int]]],
) -> bool:
    end = _connector_end(tokens, start, connectors)
    return end is not None and _right_linked(tokens, spans_by_start, end)


def _linked_after_bridge_and_connector(
    tokens: Sequence[str],
    start: int,
    connectors: set[tuple[str, ...]],
    spans_by_start: dict[int, list[tuple[int, int]]],
) -> bool:
    limit = min(len(tokens), start + MAX_CAUSAL_BRIDGE_TOKENS)
    for index in range(start, limit + 1):
        if not _bounded_bridge(tokens, start, index):
            break
        for connector in connectors:
            end = index + len(connector)
            if (
                tuple(tokens[index:end]) == connector
                and _right_linked(tokens, spans_by_start, end)
            ):
                return True
    return False


def _has_connector(
    tokens: Sequence[str],
    start: int,
    connectors: set[tuple[str, ...]],
) -> bool:
    return _connector_end(tokens, start, connectors) is not None


def _has_bridge_and_connector(
    tokens: Sequence[str],
    start: int,
    connectors: set[tuple[str, ...]],
) -> bool:
    limit = min(len(tokens), start + MAX_CAUSAL_BRIDGE_TOKENS)
    for index in range(start, limit + 1):
        if not _bounded_bridge(tokens, start, index):
            break
        if any(
            tuple(tokens[index : index + len(connector)]) == connector
            for connector in connectors
        ):
            return True
    return False


def _is_source_head(token: str) -> bool:
    return (
        token not in {_CAUSAL_BOUNDARY, _CAUSAL_POSSESSIVE}
        and token not in _SOURCE_HEAD_STOP_WORDS
        and not _is_attribution_adverb(token)
    )


def _has_possessive_source_before(tokens: Sequence[str], right: int) -> bool:
    return (
        right >= 2
        and tokens[right - 1] == _CAUSAL_POSSESSIVE
        and _is_source_head(tokens[right - 2])
    )


def _has_linked_source_before(
    tokens: Sequence[str],
    right: int,
    link_words: set[str],
) -> bool:
    first = max(0, right - MAX_CAUSAL_BRIDGE_TOKENS)
    noun_fillers = _CAUSAL_NOUN_MODIFIERS | {"a", "an", "as", "the"}
    for link_index in range(right - 1, first - 1, -1):
        if tokens[link_index] not in link_words or not _bounded_bridge(
            tokens,
            link_index + 1,
            right,
            noun_fillers,
        ):
            continue
        source_index = link_index - 1
        while (
            source_index >= first
            and tokens[source_index] != _CAUSAL_BOUNDARY
            and (
                _is_auxiliary_bridge(tokens[source_index])
                or tokens[source_index] in _OUTCOME_DETERMINERS
            )
        ):
            source_index -= 1
        if source_index >= first and _is_source_head(tokens[source_index]):
            return True
    return False


def _has_linked_source_after(
    tokens: Sequence[str],
    start: int,
    link_words: set[str] = _IDENTITY_LINK_WORDS,
) -> bool:
    limit = min(len(tokens), start + MAX_CAUSAL_BRIDGE_TOKENS)
    saw_link = False
    for index in range(start, limit):
        token = tokens[index]
        if token == _CAUSAL_BOUNDARY:
            return False
        if token in link_words:
            saw_link = True
            continue
        if saw_link and (
            token == "under" or token in _NON_ATTRIBUTION_COMPLEMENTS
        ):
            return False
        if (
            _is_auxiliary_bridge(token)
            or token in _CAUSAL_NOUN_MODIFIERS
            or token in _OUTCOME_DETERMINERS
            or token in {"as", "in", "to", "with"}
        ):
            continue
        if saw_link and _is_source_head(token):
            return True
        if not saw_link:
            return False
    return False


def _has_outcome_as_causal_source(
    tokens: Sequence[str],
    noun_index: int,
    outcomes_by_end: dict[int, list[tuple[int, int]]],
) -> bool:
    first = max(0, noun_index - MAX_CAUSAL_BRIDGE_TOKENS)
    as_index = next(
        (
            index
            for index in range(noun_index - 1, first - 1, -1)
            if tokens[index] == "as"
        ),
        None,
    )
    if as_index is None or not all(
        _is_auxiliary_bridge(token)
        or token in {_CAUSAL_POSSESSIVE, "a", "an", "its", "the", "their"}
        for token in tokens[as_index + 1 : noun_index]
    ):
        return False
    for action_index in range(as_index - 1, first - 1, -1):
        if tokens[action_index] not in {"had", "has", "have"}:
            continue
        if not _left_linked(tokens, outcomes_by_end, action_index):
            continue
        return any(
            _is_source_head(token)
            for token in tokens[action_index + 1 : as_index]
        )
    return False


def _causal_token_excerpt(tokens: Sequence[str], index: int) -> str:
    start = max(0, index - 4)
    end = min(len(tokens), index + 7)
    return " ".join(
        token
        for token in tokens[start:end]
        if token not in {_CAUSAL_BOUNDARY, _CAUSAL_POSSESSIVE}
    )


def _find_compositional_causal_attribution(tokens: Sequence[str]) -> str | None:
    outcomes_by_start, outcomes_by_end = _span_maps(tokens, _outcome_end)
    actors_by_start, actors_by_end = _span_maps(tokens, _actor_end)
    if not outcomes_by_start:
        return None

    from_actor = {("from",), ("in",), ("out", "of")}
    by_actor = {("by",)}
    to_actor = {("to",)}
    for index, predicate in enumerate(tokens):
        outcome_left = _left_linked(tokens, outcomes_by_end, index)
        outcome_right = _right_linked(tokens, outcomes_by_start, index + 1)

        if predicate in _DIRECT_CAUSAL_VERBS:
            if outcome_right:
                return _causal_token_excerpt(tokens, index)
            if (
                predicate in _PASSIVE_CAUSAL_VERBS
                and outcome_left
                and _has_connector(tokens, index + 1, by_actor)
            ):
                return _causal_token_excerpt(tokens, index)

        if predicate in _ORIGIN_VERBS | _SOURCE_VERBS:
            if outcome_right:
                return _causal_token_excerpt(tokens, index)
            if outcome_left and _has_connector(
                tokens, index + 1, from_actor | by_actor
            ):
                return _causal_token_excerpt(tokens, index)

        if predicate in _DERIVE_VERBS:
            if outcome_right:
                return _causal_token_excerpt(tokens, index)
            if outcome_left and _has_connector(
                tokens, index + 1, {("from",), ("by",)}
            ):
                return _causal_token_excerpt(tokens, index)

        if predicate in _ARISE_VERBS | _STEM_VERBS:
            connectors = (
                from_actor
                if predicate in _ARISE_VERBS
                else {("from",)}
            )
            if outcome_left and _has_connector(
                tokens, index + 1, connectors
            ):
                return _causal_token_excerpt(tokens, index)

        if predicate in _RESULT_VERBS:
            if outcome_left and _has_connector(
                tokens, index + 1, {("from",)}
            ):
                return _causal_token_excerpt(tokens, index)
            if _linked_after_connector(
                tokens,
                index + 1,
                {("in",)},
                outcomes_by_start,
            ):
                return _causal_token_excerpt(tokens, index)

        if predicate in _ATTRIBUTE_VERBS:
            if outcome_left and _has_connector(
                tokens, index + 1, to_actor
            ):
                return _causal_token_excerpt(tokens, index)
            outcome_start = _skip_adverbs(tokens, index + 1)
            for _, outcome_end in outcomes_by_start.get(outcome_start, []):
                if _has_connector(tokens, outcome_end, to_actor):
                    return _causal_token_excerpt(tokens, index)

        if predicate in _LEAD_VERBS | _TRANSLATE_VERBS:
            connectors = (
                {("to",)}
                if predicate in _LEAD_VERBS
                else {("into",)}
            )
            if _linked_after_connector(
                tokens,
                index + 1,
                connectors,
                outcomes_by_start,
            ):
                return _causal_token_excerpt(tokens, index)

        if predicate in {"responsible", "accountable"}:
            if _linked_after_connector(
                tokens,
                index + 1,
                {("for",)},
                outcomes_by_start,
            ):
                return _causal_token_excerpt(tokens, index)

        if predicate in {"because", "due", "owing", "thanks"}:
            connectors = (
                {(), ("of",)}
                if predicate == "because"
                else {("to",)}
            )
            if _left_linked(
                tokens,
                outcomes_by_end,
                index,
                _CAUSAL_EVENT_LINK_WORDS,
            ) and _has_connector(tokens, index + 1, connectors):
                return _causal_token_excerpt(tokens, index)

        if predicate in _TRACE_OR_OWE_VERBS and outcome_left:
            noun_index = _skip_adverbs(tokens, index + 1)
            if (
                noun_index < len(tokens)
                and tokens[noun_index] in {"its", "their"}
            ):
                noun_index += 1
            if (
                noun_index < len(tokens)
                and tokens[noun_index] in {"origin", "origins", "source", "sources"}
                and _has_connector(tokens, noun_index + 1, to_actor)
            ):
                return _causal_token_excerpt(tokens, index)

    noun_bridge = (
        _NOUN_LINK_WORDS
        | _CAUSAL_NOUN_MODIFIERS
        | _RESPONSIBILITY_ACTIONS
        | {_CAUSAL_POSSESSIVE, "its", "their"}
    )
    for index, noun in enumerate(tokens):
        if noun in _CAUSAL_NOUNS:
            if noun in {"origin", "origins", "source", "sources"} and (
                _has_outcome_as_causal_source(
                    tokens,
                    index,
                    outcomes_by_end,
                )
            ):
                return _causal_token_excerpt(tokens, index)
            connector = _connector_end(
                tokens,
                index + 1,
                {("behind",), ("for",), ("of",)},
            )
            if connector is not None:
                for _, outcome_end in outcomes_by_start.get(connector, []):
                    if (
                        _has_linked_source_before(
                            tokens,
                            index,
                            _IDENTITY_LINK_WORDS,
                        )
                        or _has_possessive_source_before(tokens, index)
                        or _has_linked_source_after(tokens, outcome_end)
                        or _has_bridge_and_connector(
                            tokens,
                            outcome_end,
                            {("by",), ("from",), ("in",), ("to",)},
                        )
                        or _left_linked(
                            tokens,
                            actors_by_end,
                            index,
                            noun_bridge,
                        )
                        or _right_linked(
                            tokens,
                            actors_by_start,
                            outcome_end,
                            noun_bridge,
                        )
                    ):
                        return _causal_token_excerpt(tokens, index)
            if _left_linked(
                tokens,
                outcomes_by_end,
                index,
                noun_bridge,
            ) and (
                _has_connector(
                    tokens,
                    index + 1,
                    {("from",), ("in",), ("of",), ("to",)},
                )
                or _has_linked_source_after(tokens, index + 1)
                or _linked_after_connector(
                    tokens,
                    index + 1,
                    {("from",), ("in",), ("of",), ("to",)},
                    actors_by_start,
                )
                or _right_linked(
                    tokens,
                    actors_by_start,
                    index + 1,
                    noun_bridge,
                )
            ):
                return _causal_token_excerpt(tokens, index)
            for actor_start, actor_spans in actors_by_start.items():
                if not _left_linked(tokens, outcomes_by_end, actor_start):
                    continue
                if any(
                    actor_end <= index
                    and _bounded_bridge(
                        tokens,
                        actor_end,
                        index,
                        {"a", "an", "as", "its", "the", "their"},
                    )
                    for _, actor_end in actor_spans
                ):
                    return _causal_token_excerpt(tokens, index)

        if noun in {"responsibility", "accountability"}:
            connector = _connector_end(tokens, index + 1, {("for",)})
            if connector is not None:
                for _, outcome_end in outcomes_by_start.get(connector, []):
                    if (
                        _has_linked_source_before(
                            tokens,
                            index,
                            _RESPONSIBILITY_ACTIONS | _IDENTITY_LINK_WORDS,
                        )
                        or _has_possessive_source_before(tokens, index)
                        or _has_linked_source_after(tokens, outcome_end)
                        or _left_linked(
                            tokens,
                            actors_by_end,
                            index,
                            noun_bridge,
                        )
                        or _right_linked(
                            tokens,
                            actors_by_start,
                            outcome_end,
                            noun_bridge,
                        )
                    ):
                        return _causal_token_excerpt(tokens, index)

        if noun in _CAUSAL_NOMINALIZATIONS:
            connector = _connector_end(tokens, index + 1, {("of",)})
            if connector is not None:
                for _, outcome_end in outcomes_by_start.get(connector, []):
                    if (
                        _has_linked_source_before(
                            tokens,
                            index,
                            _IDENTITY_LINK_WORDS,
                        )
                        or _has_possessive_source_before(tokens, index)
                        or _has_connector(
                            tokens,
                            outcome_end,
                            {("by",), ("from",), ("in",), ("to",)},
                        )
                        or _has_bridge_and_connector(
                            tokens,
                            outcome_end,
                            {("by",), ("from",), ("in",), ("to",)},
                        )
                        or _left_linked(
                            tokens,
                            actors_by_end,
                            index,
                            noun_bridge,
                        )
                        or _linked_after_connector(
                            tokens,
                            outcome_end,
                            {("by",), ("from",), ("in",), ("to",)},
                            actors_by_start,
                        )
                        or _linked_after_bridge_and_connector(
                            tokens,
                            outcome_end,
                            {("by",), ("from",), ("in",), ("to",)},
                            actors_by_start,
                        )
                    ):
                        return _causal_token_excerpt(tokens, index)
            if _left_linked(
                tokens,
                outcomes_by_end,
                index,
                noun_bridge,
            ) and (
                _has_connector(tokens, index + 1, {("to",)})
                or _linked_after_connector(
                    tokens,
                    index + 1,
                    {("to",)},
                    actors_by_start,
                )
            ):
                return _causal_token_excerpt(tokens, index)
    return None


def _find_causal_assertion(text: str) -> str | None:
    """Legacy diagnostic only; not a version 2 authority or safety boundary.

    This compatibility helper is intentionally absent from version 2 plan,
    narrative, evidence, verification, and attestation decisions. It is neither
    complete nor a claim about arbitrary-English semantics.
    """
    tokens, exceeded_bound = _tokenize_causal_text(text)
    if exceeded_bound:
        return "text exceeding the bounded causal scan"
    compositional_match = _find_compositional_causal_attribution(tokens)
    if compositional_match is not None:
        return compositional_match
    scan_text = re.sub(r"[_-]+", " ", text)
    legacy_match = CAUSAL_ASSERTION_PATTERN.search(scan_text)
    return legacy_match.group(0) if legacy_match else None

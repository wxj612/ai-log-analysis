from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

MASK_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b"), "<*>"),
    (re.compile(r"\b[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\b"), "<*>"),
    (re.compile(r"\b\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?\b"), "<*>"),
    (re.compile(r"\b0x[0-9a-fA-F]+\b"), "<*>"),
    (re.compile(r"\b[0-9a-fA-F]{16,}\b"), "<*>"),
    (re.compile(r"-?\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b"), "<*>"),
]

PLACEHOLDER = "<*>"


@dataclass
class ClusterInput:
    level: str
    message: str
    host_id: int = 0
    ts: datetime | None = None


@dataclass
class PatternResult:
    template: str
    level: str = ""
    count: int = 0
    host_ids: set[int] = field(default_factory=set)
    first_seen: datetime | None = None
    last_seen: datetime | None = None
    samples: list[str] = field(default_factory=list)
    timestamps: list[datetime] = field(default_factory=list)
    is_burst: bool = False

    @property
    def host_count(self) -> int:
        return len(self.host_ids)


def mask(text: str) -> str:
    result = text
    for pattern, replacement in MASK_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def tokenize(masked: str) -> list[str]:
    return [token for token in masked.split() if token]


def merge_tokens(base: list[str], incoming: list[str]) -> list[str]:
    if len(base) != len(incoming):
        return incoming
    merged: list[str] = []
    for left, right in zip(base, incoming):
        if left == right or left == PLACEHOLDER or right == PLACEHOLDER:
            merged.append(PLACEHOLDER if left != right else left)
        else:
            merged.append(PLACEHOLDER)
    return merged


def similarity(left: list[str], right: list[str]) -> float:
    if not left or len(left) != len(right):
        return 0.0
    same = sum(1 for a, b in zip(left, right) if a == b)
    return same / len(left)


def max_count_in_window(timestamps: list[datetime], window: timedelta) -> int:
    if not timestamps:
        return 0
    ordered = sorted(timestamps)
    best = 0
    start = 0
    for end in range(len(ordered)):
        while ordered[end] - ordered[start] > window:
            start += 1
        best = max(best, end - start + 1)
    return best


class LogCluster:
    def __init__(self, threshold: float = 0.7, limit: int = 20) -> None:
        self.threshold = threshold
        self.limit = limit

    def fit(self, inputs: list[ClusterInput]) -> list[PatternResult]:
        buckets: dict[int, dict[str, list[PatternResult]]] = {}
        for item in inputs:
            tokens = tokenize(mask(item.message))
            if not tokens:
                continue
            first = tokens[0]
            size = len(tokens)
            key_map = buckets.setdefault(size, {})
            candidates = key_map.get(first)
            if candidates:
                self._merge(candidates, tokens, item)
            else:
                key_map[first] = [self._new_result(tokens, item)]
        return self._finalize(buckets)

    def _new_result(self, tokens: list[str], item: ClusterInput) -> PatternResult:
        result = PatternResult(template=" ".join(tokens), level=item.level)
        self._apply(result, tokens, item)
        return result

    def _merge(self, candidates: list[PatternResult], tokens: list[str], item: ClusterInput) -> None:
        best_candidate: PatternResult | None = None
        best_tokens: list[str] = []
        best_score = -1.0
        for candidate in candidates:
            tokens_old = tokenize(candidate.template)
            score = similarity(tokens_old, tokens)
            if score >= self.threshold and score > best_score:
                best_score = score
                best_candidate = candidate
                best_tokens = tokens_old
        if best_candidate is not None:
            best_candidate.template = " ".join(merge_tokens(best_tokens, tokens))
            self._apply(best_candidate, tokens, item)
        else:
            candidates.append(self._new_result(tokens, item))

    def _apply(self, result: PatternResult, tokens: list[str], item: ClusterInput) -> None:
        result.count += 1
        result.host_ids.add(item.host_id)
        if len(result.samples) < 3:
            result.samples.append(item.message[:2000])
        if item.ts is not None:
            result.timestamps.append(item.ts)
            if result.first_seen is None or item.ts < result.first_seen:
                result.first_seen = item.ts
            if result.last_seen is None or item.ts > result.last_seen:
                result.last_seen = item.ts
        if not result.level:
            result.level = item.level

    def _finalize(self, buckets: dict[int, dict[str, list[PatternResult]]]) -> list[PatternResult]:
        results: list[PatternResult] = []
        for key_map in buckets.values():
            for candidates in key_map.values():
                results.extend(candidates)
        results.sort(key=lambda r: r.count, reverse=True)
        return results[: self.limit]


def detect_burst(results: list[PatternResult], window_minutes: int, threshold: int) -> None:
    window = timedelta(minutes=window_minutes)
    for result in results:
        result.is_burst = max_count_in_window(result.timestamps, window) >= threshold

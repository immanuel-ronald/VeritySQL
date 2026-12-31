"""Bounded, process-local context. No SQL, credentials or result rows are stored."""
import calendar
import re
import secrets
import time
from threading import Lock

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from business import BOOK, metrics, phrase

MONTH = "|".join(calendar.month_name[1:])
PERIOD = re.compile(rf"\b(?:(?:{MONTH}|H[12]|Q[1-4])(?:\s+20\d\d)?|20\d\d)\b", re.I)
CITY = {v.casefold(): city for city, aliases in BOOK.cities.items() for v in [city, *aliases]}
LOCATION = re.compile(r"\b(?:" + "|".join(map(re.escape, CITY)) + r")\b", re.I)
AMBIGUOUS = re.compile(r"\b(revenue|sales)\b", re.I)
PREFIX = re.compile(r"^(?:(?:now|only|and|for|in|what about|how about|same for|instead|show me)\s+)+", re.I)


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=1500)
    conversation_id: str | None = Field(default=None, min_length=20, max_length=80)
    preview_only: bool = False
    new_topic: bool = False


class State(BaseModel):
    resolved: str
    metric: str | None = None
    period: str | None = None
    city: str | None = None
    comparison: bool = False
    clarification: str | None = None


def replace_or_append(text, pattern, value, prefix="in"):
    if pattern.search(text):
        return pattern.sub(value, text, count=1)
    return f"{text.rstrip('?.')} {prefix} {value}"


def resolve(text, old=None):
    short = PREFIX.sub("", text.strip("?.! ")).strip()
    prior = old.resolved if old else ""
    comparison = "Compare with the same period one year earlier."
    if old and old.comparison:
        prior = prior.removesuffix(comparison).strip()
    choice = {"gross": "gross revenue", "net": "net revenue"}.get(short.lower(), short)
    changed = []
    if old and re.fullmatch(r"(?:group|break|split)(?: it| that| this)?(?: down)? by [\w ]{1,60}", short, re.I):
        dimension = re.split(r"\s+by\s+", short, maxsplit=1, flags=re.I)[1]
        text = re.sub(r"\. Group by [\w ]+\.", ".", prior).rstrip("?.") + f". Group by {dimension}."
        changed.append("grouping")
    elif old and PERIOD.fullmatch(short):
        year = re.search(r"20\d\d", old.period or "")
        if re.fullmatch(r"20\d\d", short) and old.period and not re.fullmatch(r"20\d\d", old.period):
            short = old.period.split()[0] + " " + short
        elif year and not re.search(r"20\d\d", short):
            short += " " + year.group()
        text = replace_or_append(prior, PERIOD, short)
        changed.append("period")
    elif old and LOCATION.fullmatch(short):
        text = replace_or_append(prior, LOCATION, CITY[short.casefold()])
        changed.append("city")
    elif old and short.lower() in ("all cities", "everywhere", "remove city filter"):
        text = re.sub(r"\b(?:in|to|for)\s+(?:" + LOCATION.pattern + ")", "", prior, flags=re.I)
        text = LOCATION.sub("", text)
        changed.append("city")
    elif old and short.lower() in ("all time", "all periods", "remove date filter"):
        text = re.sub(r"\b(?:in|for|during)\s+(?:" + PERIOD.pattern + ")", "", prior, flags=re.I)
        text = PERIOD.sub("", text)
        changed.append("period")
    elif old and (old.metric or AMBIGUOUS.search(prior)) and any(
            choice.lower() in m.aliases for m in BOOK.metrics.values()):
        if old.metric:
            aliases = sorted(BOOK.metrics[old.metric].aliases, key=len, reverse=True)
            pattern = re.compile(r"\b(?:" + "|".join(map(re.escape, aliases)) + r")\b", re.I)
        else:
            pattern = AMBIGUOUS
        text = pattern.sub(choice, prior, count=1)
        changed.append("metric")
    elif old and re.fullmatch(r"compare (?:it |that )?(?:with |to )?(?:last|previous) year", short, re.I):
        text = prior.rstrip("?.") + ". " + comparison
        changed.append("comparison")
    elif old and short.lower() in ("no comparison", "remove comparison"):
        text = prior.replace(comparison, "").strip()
        changed.append("comparison")
    elif old and old.clarification and not metrics(text) and len(text.split()) <= 6:
        text = f"{prior.rstrip('?.')}. Clarification: {text}"

    if old and old.comparison and changed and "comparison" not in changed:
        text = text.rstrip("?.") + ". " + comparison
    text = LOCATION.sub(lambda m: CITY[m.group().casefold()], text)
    text = " ".join(text.split())
    if len(text) > 2000:
        raise HTTPException(422, "Context too long. Start a new topic.")
    keys = metrics(text)
    periods = PERIOD.findall(text)
    cities = LOCATION.findall(text)
    ask = None
    if not keys and AMBIGUOUS.search(text):
        ask = "Do you mean gross revenue before refunds or net revenue after refunds?"
    elif len(periods) == 1 and not re.search(r"20\d\d", periods[0]):
        ask = f"Which year should I use for {periods[0]}?"
    elif comparison in text and not periods:
        ask = "Which base year should I compare?"
    elif not old and (PERIOD.fullmatch(short) or LOCATION.fullmatch(short)):
        ask = "What would you like to measure?"
    return State(resolved=text, metric=keys[0] if len(keys) == 1 else None,
                 period=periods[0] if len(periods) == 1 else None,
                 city=cities[0] if len(cities) == 1 else None, comparison=comparison in text,
                 clarification=ask), changed


class Memory:
    def __init__(self, ttl=1800, capacity=256):
        self.ttl = ttl
        self.capacity = capacity
        self.sessions = {}
        self.lock = Lock()

    def prune(self):
        now = time.monotonic()
        for key in list(self.sessions):
            if self.sessions[key][0] <= now:
                del self.sessions[key]

    def read(self, token):
        if token is None:
            return None
        with self.lock:
            self.prune()
            if token not in self.sessions:
                raise HTTPException(404, "Conversation expired or unknown")
            return self.sessions[token][1]

    def commit(self, token, previous, state):
        with self.lock:
            self.prune()
            if token and (token not in self.sessions or self.sessions[token][1] is not previous):
                raise HTTPException(409, "Conversation changed. Retry this turn.")
            if not token:
                token = secrets.token_urlsafe(32)
                if len(self.sessions) >= self.capacity:
                    del self.sessions[min(self.sessions, key=lambda k: self.sessions[k][0])]
            self.sessions[token] = (time.monotonic() + self.ttl, state)
            return token

    def forget(self, token):
        with self.lock:
            self.sessions.pop(token, None)

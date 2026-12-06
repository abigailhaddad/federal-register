"""Claude calls with structured outputs, a hard per-run dollar cap, and the text checks used on every answer.

Models: claude-haiku-5-5 screens the regex candidates (cheap, generous); claude-sonnet-5-5 decides and explains.
Every call is priced from the usage the API returns and added to a ledger; before a call, its worst case
(input estimate plus max_tokens of output) is checked against the cap. If it could go over, CapReached is raised and
the whole run stops (run.main exits 4 before anything is drafted or sent): the email never goes out with documents
Claude didn't judge (Abigail, 2026-12-01). The cap is set well above real spend so this should not happen.
"""
from __future__ import annotations

import os
import re
from decimal import ROUND_HALF_UP, Decimal

from .config import load as _cfg

# Models, prices ($ per million tokens) and the weekly cap live in config/<slug>.yaml (fr-ai: config/fr-ai.yaml).
SCREEN_MODEL = _cfg()["models"]["screen"]
PICK_MODEL = _cfg()["models"]["pick"]
PRICES = {m: (p["input"], p["output"]) for m, p in _cfg()["prices_per_million_tokens"].items()}
WEEKLY_CAP = float(os.environ.get("FR_AI_WEEKLY_CAP_USD", _cfg()["weekly_cap_usd"]))
# Server-side refusal fallback for Sonnet 5.5 (routes a declined request by category). Haiku 5.5 has none.
SONNET_FALLBACK = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}


class CapReached(RuntimeError):
    pass


class Ledger:
    def __init__(self, cap: float = WEEKLY_CAP):
        self.cap = cap
        self.spent = 0.0
        self.calls: list[dict] = []
        self.tier = "main"   # set by the run before each document; costs are reported per tier

    def worst_case(self, model: str, chars: int, max_tokens: int) -> float:
        pin, pout = PRICES[model]
        return (chars / 3.0) / 1e6 * pin + max_tokens / 1e6 * pout   # 3 chars/token is a high estimate of input

    def check(self, model: str, chars: int, max_tokens: int) -> None:
        if self.spent + self.worst_case(model, chars, max_tokens) > self.cap:
            raise CapReached(f"spent ${self.spent:.3f} of ${self.cap:.2f}; next {model} call could exceed the cap")

    def add(self, model: str, usage, purpose: str) -> None:
        pin, pout = PRICES[model]
        inp = (getattr(usage, "input_tokens", 0) or 0) + (getattr(usage, "cache_creation_input_tokens", 0) or 0)
        inp += (getattr(usage, "cache_read_input_tokens", 0) or 0)
        out = getattr(usage, "output_tokens", 0) or 0
        cost = inp / 1e6 * pin + out / 1e6 * pout
        self.spent += cost
        self.calls.append({"model": model, "purpose": purpose, "tier": self.tier, "input_tokens": inp, "output_tokens": out,
                           "usd": round(cost, 5)})
        if self.spent > self.cap:   # the running tally: a call that cost more than its estimate still stops the run
            raise CapReached(f"spent ${self.spent:.3f}, over the ${self.cap:.2f} cap")

    def summary(self) -> dict:
        by = {}
        for c in self.calls:
            b = by.setdefault(c["model"], {"calls": 0, "input_tokens": 0, "output_tokens": 0, "usd": 0.0})
            b["calls"] += 1
            b["input_tokens"] += c["input_tokens"]
            b["output_tokens"] += c["output_tokens"]
            b["usd"] = round(b["usd"] + c["usd"], 5)
        tiers = {}
        for c in self.calls:
            tiers[c["tier"]] = round(tiers.get(c["tier"], 0.0) + c["usd"], 5)
        return {"cap_usd": self.cap, "spent_usd": round(self.spent, 4), "by_model": by, "by_tier": tiers}


_client = None


def client():
    global _client
    if _client is None:
        from topic_mail import anthropic_client   # retries overloads and rate limits for minutes, not seconds
        _client = anthropic_client()
    return _client


def parse(model: str, output_cls, system: str, user: str, ledger: Ledger, purpose: str,
          max_tokens: int, effort: str):
    """One structured-output call. Returns the parsed object, or None on a refusal / unusable answer."""
    ledger.check(model, len(system) + len(user), max_tokens)
    extra = SONNET_FALLBACK if model == PICK_MODEL else {}
    r = client().beta.messages.parse(
        model=model, max_tokens=max_tokens, system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": effort}, output_format=output_cls, **extra)
    ledger.add(getattr(r, "model", model) if getattr(r, "model", None) in PRICES else model, r.usage, purpose)
    if r.stop_reason == "refusal" or r.parsed_output is None:
        return None
    return r.parsed_output


# ---------- text checks ----------

def norm(s: str, join_line_hyphens: bool = True) -> str:
    s = (s or "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = s.replace("–", "-").replace("­", "")
    s = s.replace("``", '"').replace("''", '"')        # GPO raw text writes quotation marks as ``...'' (2026-22837)
    s = re.sub(r"\[\[Page \d+\]\]", " ", s)            # GPO page markers
    s = re.sub(r"\\\d+\\", "", s)                      # GPO footnote markers (\1\)
    s = re.sub(r"-{5,}", " ", s)                          # separator lines (a date split across a page)
    # A dash between words: GPO writes an em dash as "--" ("venture--including", 2026-23865); a quote may have "—",
    # "--" or a spaced " - ". All become one " -- ".
    s = re.sub(r"\s*(?:—|-{2,4})\s*|\s+-\s+", " -- ", s)
    # words hyphenated across a line break in GPO text; or, without joining, a real hyphen that ends a line
    s = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2" if join_line_hyphens else r"\1-\2", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def quote_in(quote: str, text: str, min_words: int = 6) -> bool:
    """True when the quote appears word for word in the text (case, quotes, dashes and whitespace normalized).
    A hyphen at the end of a GPO line is either a word split by the line ("regu-\\nlation") or a real hyphen
    ("SUB-\\n1011", 2026-23865), so the text is tried both ways."""
    q = norm(quote).strip(' ."\'…;:,')
    if len(q.split()) < min_words:
        return False
    return q in norm(text) or q in norm(text, join_line_hyphens=False)


def numbers(s: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", s or "")}


# 2026-11-30: dollar rounding for every Federal Data Stories email. Under $10 million: millions with one decimal, ".0"
# dropped ($4.7 million, $5 million); $10 million to under $1 billion: whole millions ($136 million from $135.6
# million); $1 billion and up: billions with one decimal, ".0" dropped ($1.5 billion from $1.53 billion, $40 billion;
# 2026-12-01). Half-up on the decimal value, so $9.95 million is $10 million, $999.5 million is $1 billion and
# $1.05 billion is $1.1 billion.
def _q(d: Decimal, places: int) -> Decimal:
    return d.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def _plain(d: Decimal) -> str:
    s = f"{d:f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def round_money_parts(x: float) -> tuple[str, str, str]:
    """(sign, number, unit) for |x| of $1 million or more, unit 'M' or 'B': 135.6e6 -> ('', '136', 'M')."""
    a = abs(Decimal(repr(float(x))))
    m1 = _q(a / Decimal(10**6), 1)
    if m1 < 10:
        return ("-" if x < 0 else ""), _plain(m1), "M"
    m0 = _q(a / Decimal(10**6), 0)
    if m0 < 1000:
        return ("-" if x < 0 else ""), _plain(m0), "M"
    return ("-" if x < 0 else ""), _plain(_q(a / Decimal(10**9), 1)), "B"


def round_money(x: float) -> str:
    """$315,700,000 -> '$316 million'; 1,534,000,000 -> '$1.5 billion'."""
    sign, n, u = round_money_parts(x)
    return f"{sign}${n} {'million' if u == 'M' else 'billion'}"


# $315,700,000 / $315.7 million / $1.2 billion / $316M / $250 Billion
MONEY = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)(?:\s*(million|billion|[MB])\b)?", re.I)


def dollar_amounts(s: str) -> list[float]:
    out = []
    for num, unit in MONEY.findall(s or ""):
        v = float(num.replace(",", "").rstrip("."))
        out.append(v * {"m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9}.get(unit.lower(), 1))
    return out


def numbers_not_in(text: str, source: str) -> set[str]:
    """Numbers in text the source lacks. A dollar figure written in the rounded form of a dollar amount in the source
    ('$316 million' for '$315,700,000') counts as in the source; any other figure must appear there digit for digit."""
    rounded = {round_money_parts(v)[1:] for v in dollar_amounts(source) if abs(v) >= 1e6}

    def keep(m: re.Match) -> str:
        unit = (m.group(2) or "")[:1].upper()
        return " " if unit and (m.group(1).replace(",", ""), unit) in rounded else m.group(0)
    return numbers(MONEY.sub(keep, text or "")) - numbers(source)


# Phrases about the model's own inputs, advice to the reader, and hype: a "why" with any of these is rejected.
BANNED = re.compile(
    r"\b(?:excerpt|provided|the text (?:says|does)|the document (?:does not|doesn't)|not specified|unclear|"
    r"you should|readers should|worth (?:watching|reading)|keep an eye|stakeholders should|"
    r"groundbreaking|landmark|sweeping|game[- ]chang|crucial|pivotal|significant(?:ly)? (?:step|move)|"
    r"\bhe\b|\bshe\b|\bhis\b|\bher\b)\b", re.I)

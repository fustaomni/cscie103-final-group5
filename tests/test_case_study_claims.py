# tests/test_case_study_claims.py
"""The Instagram case study cites twelve sources, each once, and every claim names one (E.15).

2026 citation practice keeps a claim register beside the draft: a stable identifier, the exact
assertion, its date, a status and its sources. Here the sources are a table of their own, one row
per URL, so one source can never appear under two numbers. Every supported claim names one of
them and belongs to Instagram alone; excluded and dropped claims keep the URL that shows why. The
deck cites sources, never claims, and cites every one, as the published PDF does.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import Field

from contract_base import Contract, from_document

ROOT = Path(__file__).resolve().parent.parent
CASE = ROOT / "case-studies" / "instagram"
REGISTER = CASE / "claims.toml"
DECK = CASE / "deck.md"
# ISO-8601 STRINGS, NOT TOML DATES: source:apply validates TOML as JSON values (D.284).
ISO_DATE = r"^\d{4}-\d{2}-\d{2}$"
HTTPS = r"^https://\S+$"
SOURCES = 12
# THE COURSE TEMPLATE'S SECTIONS, IN ITS ORDER (CaseStudy-Template.pdf).
SECTIONS = (
    "Use Case & Company Background",
    "Present State",
    "Vision & Goals of Expected State",
    "Summarize the Tech/Business current & future states",
    "Proposed Architecture",
    "Implementation Details & Analysis",
    "Summarize & Next Steps",
    "References",
)
CITATION = re.compile(r"\[(S\d{2})\]")
FIGURE = re.compile(r"\d+(\.\d+)?\s?(%|percent\b|billion\b|million\b|x\b)")


class _Source(Contract):
    id: str = Field(pattern=r"^S\d{2}$")
    title: str = Field(min_length=1)
    url: str = Field(pattern=HTTPS)
    date: str = Field(pattern=ISO_DATE)


class _Claim(Contract):
    id: str = Field(pattern=r"^C\d{2}$")
    assertion: str = Field(min_length=1)
    status: Literal["supported", "excluded", "dropped"]
    scope: Literal["instagram", "instagram-and-facebook", "facebook", "meta"]
    date: str = Field(pattern=ISO_DATE)
    slide: str = Field(min_length=1)
    source: str = ""
    evidence: str = ""


class _Register(Contract):
    contract: Literal["case-study-claims/v2"]
    retrieved: str = Field(pattern=ISO_DATE)
    sources: tuple[_Source, ...] = Field(min_length=1)
    claims: tuple[_Claim, ...] = Field(min_length=1)


def _register() -> _Register:
    """The claim register, read strictly through from_document, as every contract file is."""
    return from_document(_Register, tomllib.loads(REGISTER.read_text(encoding="utf-8")))


def test_every_source_is_listed_once_and_every_claim_names_one() -> None:
    register = _register()
    ids = [source.id for source in register.sources]
    urls = [source.url for source in register.sources]
    claim_ids = [claim.id for claim in register.claims]
    supported = [claim for claim in register.claims if claim.status == "supported"]
    others = [claim for claim in register.claims if claim.status != "supported"]
    unsourced = [c.id for c in supported if c.source not in ids or c.evidence]
    foreign = [c.id for c in supported if c.scope != "instagram"]
    unevidenced = [c.id for c in others if c.source or not re.fullmatch(HTTPS, c.evidence)]
    orphans = sorted(set(ids) - {claim.source for claim in supported})
    future = [s.id for s in register.sources if s.date > register.retrieved]
    future += [c.id for c in register.claims if c.date > register.retrieved]
    assert ids == [f"S{n:02d}" for n in range(1, SOURCES + 1)], ids
    assert len(set(urls)) == len(urls), urls
    assert len(set(claim_ids)) == len(claim_ids), claim_ids
    assert len(supported) > 0, claim_ids
    assert unsourced == [], unsourced
    assert foreign == [], foreign
    assert unevidenced == [], unevidenced
    assert orphans == [], orphans
    assert future == [], future


def test_every_figure_in_the_deck_cites_a_listed_source() -> None:
    """The deck follows the template, cites every listed source, and no figure goes uncited."""
    deck = DECK.read_text(encoding="utf-8")
    lines = deck.splitlines()
    headings = tuple(line[3:].strip() for line in lines if line.startswith("## "))
    listed = {source.id for source in _register().sources}
    cited = set(CITATION.findall(deck))
    uncited = [line for line in lines if FIGURE.search(line) and not CITATION.search(line)]
    assert headings == SECTIONS, headings
    assert len(cited) > 0, lines[:5]
    assert sorted(cited - listed) == [], sorted(cited - listed)
    assert sorted(listed - cited) == [], sorted(listed - cited)
    assert uncited == [], uncited


# E.16: each source as opened live, URL by URL: (url, date, title).
Q4 = "https://s21.q4cdn.com/399680738/files/"
VERIFIED = {
    "S01": (
        "https://www.slideshare.net/SparkSummit/lessons-learned-developing-and-managing-"
        "massive-300tb-apache-spark-pipelines-in-production-with-brandon-carl",
        "2017-10-31",
        "Spark Summit, Lessons Learned Developing and Managing Massive (300TB+) Apache Spark "
        "Pipelines in Production, Brandon Carl, Instagram",
    ),
    "S02": (
        Q4 + "doc_financials/2022/q2/Meta-Q2-2022-Earnings-Call-Transcript.pdf",
        "2022-07-27",
        "Meta, Q2 2022 earnings call transcript",
    ),
    "S03": (
        Q4 + "doc_financials/2023/q1/META-Q1-2023-Earnings-Call-Transcript.pdf",
        "2023-04-26",
        "Meta, Q1 2023 earnings call transcript",
    ),
    "S04": (
        "https://engineering.fb.com/2023/08/09/ml-applications/"
        "scaling-instagram-explore-recommendations-system/",
        "2023-08-09",
        "Engineering at Meta, Scaling the Instagram Explore recommendations system",
    ),
    "S05": (
        Q4 + "doc_financials/2024/q1/META-Q1-2024-Earnings-Call-Transcript.pdf",
        "2024-04-24",
        "Meta, Q1 2024 earnings call transcript",
    ),
    "S06": (
        "https://www.socialmediatoday.com/news/instagram-shares-algorithm-insights-2025/738034/",
        "2025-01-22",
        "Social Media Today, Instagram Shares Algorithm Insights To Inform Strategy",
    ),
    "S07": (
        "https://engineering.fb.com/2025/05/21/production-engineering/"
        "journey-to-1000-models-scaling-instagrams-recommendation-system/",
        "2025-05-21",
        "Engineering at Meta, Journey to 1000 models: Scaling Instagram's recommendation system",
    ),
    "S08": (
        "https://www.neowin.net/news/"
        "instagram-joins-the-3-billion-monthly-active-club-alongside-facebook-and-whatsapp/",
        "2025-09-24",
        "Neowin, Instagram joins the 3 billion monthly active club alongside Facebook and WhatsApp",
    ),
    "S09": (
        Q4 + "doc_financials/2026/q1/META-Q1-2026-Earnings-Call-Transcript.pdf",
        "2026-04-29",
        "Meta, Q1 2026 earnings call transcript",
    ),
    "S10": (
        "https://www.engadget.com/2160560/"
        "instagrams-recommendation-algorithm-will-penalize-unoriginal-photo-and-carousel-posts/",
        "2026-04-30",
        "Engadget, Instagram's recommendation algorithm will penalize 'unoriginal' photo and "
        "carousel posts",
    ),
    "S11": (
        "https://www.mediapost.com/publications/article/414773/"
        "instagram-algorithm-update-discourages-reposted-co.html",
        "2026-05-01",
        "MediaPost, Instagram Algorithm Update Discourages Reposted Content",
    ),
    "S12": (
        Q4 + "content_files/META-Q3-2026-Earnings-Call-Transcript.pdf",
        "2026-10-21",
        "Meta, Q3 2026 earnings call transcript",
    ),
}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _display(iso: str) -> str:
    year, month, day = (int(part) for part in iso.split("-"))
    return f"{day} {MONTHS[month - 1]} {year}"


def test_each_source_matches_its_verified_url_date_and_title() -> None:
    data = tomllib.loads(REGISTER.read_text(encoding="utf-8"))
    sources = {s["id"]: (s["url"], s["date"], s["title"]) for s in data["sources"]}
    listed = {
        m.group(1): m.group(2)
        for line in DECK.read_text(encoding="utf-8").splitlines()
        if (m := re.match(r"^- \[(S\d{2})\] (.+)$", line))
    }
    expected = {sid: f"{t}, {_display(d)}. {u}" for sid, (u, d, t) in VERIFIED.items()}
    dated = {s["id"]: s["date"] for s in data["sources"]}
    stale = sorted(
        c["id"]
        for c in data["claims"]
        if c.get("source") and c.get("date") != dated.get(c["source"])
    )
    assert sources == VERIFIED, sources
    assert listed == expected, listed
    assert stale == [], stale


def test_no_unverified_figure_or_unsourced_stage_remains() -> None:
    register = REGISTER.read_text(encoding="utf-8")
    deck = DECK.read_text(encoding="utf-8")
    gone = (
        "90 TB",
        "about 300 TB of input",
        "MarketBeat",
        "marketbeat.com",
        "Late-stage ranking: Reels as sequences",
        "feedback as new client events",
    )
    left = sorted(g for g in gone if g in register or g in deck)
    present = ("Final reranking (Explore)", "become training data")
    missing = sorted(p for p in present if p not in deck)
    cites = {
        "75 percent of US recommendations": "[S11]",
        "no longer eligible for recommendation": "[S10]",
        "carousels are original": "[S10]",
    }
    clauses = [c for line in deck.splitlines() for c in re.split(r";\s", line)]
    miscited = sorted(
        phrase
        for phrase, cite in cites.items()
        for clause in clauses
        if phrase in clause and cite not in clause
    )
    assert left == [], left
    assert missing == [], missing
    assert miscited == [], miscited

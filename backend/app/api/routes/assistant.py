"""Local, read-only roster retrieval. Only the existing edit workflow can save a change."""

import logging
import re
from collections import Counter, OrderedDict, deque
from datetime import date, timedelta
from math import hypot
from threading import Lock
from time import monotonic
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.routes.workforce import profile, today
from app.db.base import utcnow
from app.db.session import get_db
from app.models.doctor import Doctor
from app.models.duty import DutyAssignment
from app.models.enums import DutyType, UserRole
from app.models.roster_publication import RosterDraft, RosterDraftAssignment
from app.models.user import User
from app.services.analytics_service import month_bounds
from app.services.roster_publication import RosterPublicationService
from app.services.roster_scheduler import RosterScheduler

router = APIRouter()
log = logging.getLogger(__name__)
_limits = OrderedDict()
_lock = Lock()


def throttle(uid):
    now = monotonic()
    with _lock:
        queue = _limits.setdefault(uid, deque())
        _limits.move_to_end(uid)
        if len(_limits) > 10000:
            _limits.popitem(last=False)
        while queue and queue[0] <= now - 60:
            queue.popleft()
        if len(queue) >= 30:
            raise HTTPException(
                429, "Please wait a minute.", headers={"Retry-After": "60"}
            )
        queue.append(now)


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1, max_length=300)
    day: date = Field(ge=date(2020, 1, 1), le=date(2100, 12, 31))
    language: Literal["en", "bn"] = "en"
    draft: bool = False
    shift: DutyType | None = None
    previous: Literal["next", "day", "gaps", "suggest", "why"] | None = None
    offset: int = Field(default=0, ge=0, le=186)


# Nearest example by character trigram cosine similarity, including Bengali combining marks.
def vector(text):
    s = "  " + text.strip(" ?!।") + "  "
    counts = Counter(s[i : i + 3] for i in range(len(s) - 2))
    norm = hypot(*counts.values())
    return {k: n / norm for k, n in counts.items()}


_examples = {
    "next": [
        "my next shift",
        "when am i working",
        "when is my next duty",
        "when do i work next",
        "আমার পরের ডিউটি",
        "আমার পরবর্তী শিফট কবে",
    ],
    "day": [
        "show schedule",
        "who is working",
        "my duties",
        "who is on duty",
        "show roster",
        "today",
        "tomorrow",
        "আজ",
        "আগামীকাল",
        "আজকের ডিউটি",
        "ডিউটি দেখান",
    ],
    "gaps": [
        "which shifts are uncovered",
        "show vacancies",
        "find gaps",
        "open shifts",
        "missing coverage",
        "খালি শিফট",
        "কোন শিফট খালি",
    ],
    "suggest": [
        "eligible doctors",
        "who can cover",
        "suggest a doctor",
        "recommend cover",
        "কাকে দেওয়া যায়",
        "যোগ্য ডাক্তার",
    ],
    "why": [
        "why is this assignment blocked",
        "explain blockers",
        "why not",
        "কেন বাধা",
        "কেন সম্ভব নয়",
    ],
}
_index = [
    (intent, vector(sample)) for intent, items in _examples.items() for sample in items
]


def classify(text, previous):
    if re.search(
        r"ignore|publish\b|delete|approve|password|phone|email|address|patient|prescribe|diagnos|ফোন|ইমেইল|অনুমোদন|রোগী",
        text,
    ):
        return None
    if previous and re.fullmatch(
        r"(?:tell me |say it |answer )?in (?:english|bangla)[.!? ]*", text
    ):
        return previous
    if previous and re.fullmatch(
        r"(again|refresh|more|english|বাংলা|in english|in bangla|বাংলায়|আরও|আবার|what about tomorrow|tomorrow|আগামীকাল)[?।! ]*",
        text,
    ):
        return (
            "day"
            if previous == "next" and ("tomorrow" in text or "আগামীকাল" in text)
            else previous
        )
    if re.search(r"blocked|blocker|why|কেন", text):
        return "why"
    if re.search(r"eligible|suggest|recommend|can cover|যোগ্য|সুপারিশ", text):
        return "suggest"
    if re.search(r"uncovered|vacan|missing|gap|unfilled|খালি", text):
        return "gaps"
    if re.search(r"next (?:duty|shift)|পরের ডিউটি|পরবর্তী শিফট", text):
        return "next"
    if re.search(r"schedule|on duty|ডিউটি দেখান", text):
        return "day"
    q = vector(text)
    score, intent = max(
        (sum(q.get(k, 0) * w for k, w in x.items()), i) for i, x in _index
    )
    return intent if score >= 0.44 else None


_reasons = {
    "ON_LEAVE": ("Approved leave", "অনুমোদিত ছুটি"),
    "WEEKLY_OFF": ("Weekly day off", "সাপ্তাহিক ছুটি"),
    "DOUBLE_DUTY": ("Already assigned", "ইতিমধ্যে ডিউটি আছে"),
    "OVERLOADED": ("Monthly limit", "মাসিক সীমা"),
    "CONSECUTIVE_NIGHT": ("Adjacent night", "পরপর রাত"),
}


@router.post("/ask")
def ask(
    q: Question,
    response: Response,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    throttle((db.info.get("visit"), user.id))
    response.headers["Cache-Control"] = "no-store"
    text = q.message.casefold().translate(str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789"))
    bn = (
        False
        if "english" in text
        else bool("bangla" in text or re.search("[ঀ-৿]", text) or q.language == "bn")
    )

    def tr(en, bengali):
        return bengali if bn else en

    intent = classify(text, q.previous)
    admin = user.role in (UserRole.ADMIN, UserRole.SUPER_ADMIN)
    mine = user.role == UserRole.DOCTOR
    log.info("roster_lookup role=%s intent=%s", user.role.value, intent or "unknown")
    if (
        (
            (q.draft or intent in ("why", "suggest") or re.search("draft|খসড়া", text))
            and not admin
        )
        or (mine and intent == "gaps")
        or (intent == "next" and not mine)
    ):
        raise HTTPException(
            403,
            tr("This lookup is unavailable for your role.", "এই তথ্য দেখার অনুমতি নেই।"),
        )
    doctor = profile(user) if mine else None
    day = q.day
    result = {
        "language": "bn" if bn else "en",
        "intent": intent,
        "checked": utcnow(),
        "items": [],
        "day": day,
        "draft": False,
    }

    def reply(en, bengali, **extra):
        return {**result, "message": tr(en, bengali), **extra}

    current = today()
    dates = re.findall(r"\d{4}-\d{2}-\d{2}", text)
    explicit = bool(dates or re.search(r"\btoday\b|\btomorrow\b|আজ|আগামীকাল", text))
    try:
        if len(dates) + int(bool(re.search(r"\btoday\b|আজ", text))) + int(
            bool(re.search(r"\btomorrow\b|আগামীকাল", text))
        ) > 1 or re.search(
            r"monday|tuesday|wednesday|thursday|friday|saturday|sunday|বার\b|next month|next week|yesterday|গতকাল|\d",
            re.sub(r"\d{4}-\d{2}-\d{2}", "", text),
        ):
            raise ValueError
        if dates:
            day = date.fromisoformat(dates[0])
        elif "tomorrow" in text or "আগামীকাল" in text:
            day = current + timedelta(days=1)
        elif "today" in text or "আজ" in text:
            day = current
        if not 2020 <= day.year <= 2100:
            raise ValueError
    except ValueError:
        return reply(
            "Choose an exact date or use YYYY-MM-DD.",
            "তারিখ বাছুন অথবা YYYY-MM-DD লিখুন।",
            intent=None,
        )
    if not intent:
        return reply(
            "Ask about a schedule using one of the shortcuts.",
            "সময়সূচি জানতে নিচের বিকল্প বেছে নিন।",
        )
    draft_mode = (
        (q.draft or "draft" in text or "খসড়া" in text)
        and "published" not in text
        and "প্রকাশিত" not in text
    )
    if intent == "next":
        day = (
            db.query(DutyAssignment.duty_date)
            .filter(
                DutyAssignment.doctor_id == doctor.id,
                DutyAssignment.duty_date >= current,
            )
            .order_by(DutyAssignment.duty_date)
            .limit(1)
            .scalar()
        )
        if not day:
            return reply(
                "No published duties from today onward.",
                "আজ থেকে কোনো প্রকাশিত ডিউটি নেই।",
                day=current,
                link="/",
            )
    period = {"month": day.month, "year": day.year}
    scheduler = RosterScheduler(db)
    rev = scheduler.roster_revision(**period)["revision"]
    link = f"/roster?month={day.month}&year={day.year}&day={day.isoformat()}"
    result.update(day=day, revision=rev, link=link, draft=draft_mode)
    model = DutyAssignment
    query = db.query(model)
    if mine:
        query = query.filter(model.doctor_id == doctor.id)
    if draft_mode:
        draft = (
            db.query(RosterDraft)
            .filter_by(**period)
            .filter(RosterDraft.status != "published")
            .order_by(RosterDraft.id.desc())
            .first()
        )
        result["link"] = link + "#draft-review"
        if not draft:
            return reply("No open draft this month.", "এই মাসে কোনো খসড়া নেই।")
        result.update(draft_id=draft.id, draft_revision=draft.draft_revision)
        if draft.base_revision != rev:
            return reply(
                "The draft is stale. Review the published roster.",
                "খসড়া পুরোনো। প্রকাশিত রোস্টার দেখুন।",
            )
        model = RosterDraftAssignment
        query = db.query(model).filter_by(draft_id=draft.id)
    start, end = month_bounds(**period)
    if intent != "gaps" or explicit:
        start = end = day
    rows = (
        query.filter(model.duty_date.between(start, end))
        .order_by(model.duty_date, model.id)
        .all()
    )
    slots = {(r.duty_date, r.duty_type) for r in rows}
    if intent in ("day", "next"):
        result["items"] = [
            {"day": day, "shift": r.duty_type, "name": None if mine else r.doctor.name}
            for r in rows
        ]
        if not rows:
            return reply("No duties found for this date.", "এই তারিখে ডিউটি নেই।")
        return reply(
            "Next duty day, including today."
            if intent == "next"
            else "Scheduled duties",
            "আজসহ পরবর্তী ডিউটি" if intent == "next" else "নির্ধারিত ডিউটি",
        )
    missing = [
        (start + timedelta(days=i), shift)
        for i in range((end - start).days + 1)
        for shift in DutyType
        if (start + timedelta(days=i), shift) not in slots
    ]
    if intent == "gaps":
        # Show actionable vacancies first, but retain earlier dates for monthly review.
        missing.sort(key=lambda slot: slot[0] < current)
        items = [{"day": d, "shift": s} for d, s in missing[q.offset : q.offset + 6]]
        return reply(
            f"{len(missing)} uncovered slots · {start} – {end}",
            f"{len(missing)}টি খালি শিফট · {start} – {end}",
            items=items,
            more=q.offset + len(items) < len(missing),
        )
    shift = next((s for s in DutyType if s.value.lower() in text), q.shift)
    if not shift:
        if not missing:
            return reply("All slots are filled on this date.", "এই দিনের সব শিফট পূর্ণ।")
        shift = missing[0][1]
    result["shift"] = shift
    if (day, shift) in slots:
        return reply(
            "Already filled. Review the roster for replacements.",
            "শিফট পূর্ণ। পরিবর্তনের জন্য রোস্টার দেখুন।",
        )
    context = (
        RosterPublicationService(db)._draft_context(draft, exclude_ids=set())
        if draft_mode
        else scheduler._build_context(*month_bounds(**period))
    )
    definition = scheduler._definition_for(shift)
    candidates = []
    blocked = Counter()
    for doc in db.query(Doctor).filter(Doctor.is_active.is_(True)).order_by(Doctor.id):
        count = context.monthly_counts[doc.id]
        reasons = scheduler._candidate_blockers(
            doctor=doc,
            duty_date=day,
            definition=definition,
            context=context,
            monthly_count=count,
        )
        if reasons:
            blocked.update(r["code"] for r in reasons)
        else:
            candidates.append(
                {
                    "id": doc.id,
                    "name": doc.name,
                    "count": count,
                    "limit": doc.max_monthly_duty,
                }
            )
    candidates.sort(key=lambda x: x["count"] / max(x["limit"], 1))
    reasons = ", ".join(
        f"{tr(*_reasons[code])} × {n}"
        for code, n in blocked.items()
        if code in _reasons
    )
    result.update(
        items=candidates[:3],
        reasons=reasons,
        can_review=not draft_mode and day >= current,
    )
    return reply(
        f"{len(candidates)} eligible · lowest share of monthly limit first.",
        f"{len(candidates)} জন যোগ্য। মাসিক সীমার অনুপাতে কম ডিউটি আগে।",
    )

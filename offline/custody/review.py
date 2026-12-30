"""Offline custody evidence review. No authority, provider inputs or side effects."""
from dataclasses import dataclass
from enum import Enum, auto

from offline.receipts.incident import ACTIONS, DOMAINS, check


class Result(Enum):
    DEFER = auto()
    OWNER_REVIEW_ONLY = auto()
    DISPOSAL_REVIEW_ONLY = auto()
    STOP_AND_RECONCILE = auto()
    RETIRE_VERSION = auto()

    def __bool__(self):
        raise TypeError("review results are not permissions")


class Event(Enum):
    EXPOSURE = auto()
    DISPOSAL_REPORTED = auto()
    PUBLIC_RECORD_REVIEWED = auto()
    MATERIAL_LOST = auto()
    UNKNOWN = auto()


@dataclass(frozen=True, slots=True)
class Plan:
    domain: str
    version: int
    release: int
    policy: int
    start: int
    handling_end: int
    review_due: int
    replacement_due: int
    exception_end: int
    release_end: int
    material_end: int
    app_key_ref: int
    kms_ref: int
    manifest_ref: int
    owner: str = "Nano"
    backup: bool = False
    alternate: bool = False


@dataclass(frozen=True, slots=True)
class Evidence:
    plan: Plan
    source: str
    control: str
    observed: int
    expires: int
    confirmed: bool


@dataclass(frozen=True, slots=True)
class Record:
    plan: Plan
    event: Event
    actor: str
    tick: int


# Each label denotes a separate simulated claim. Audit reviews the controls,
# never physical access or the alleged absence of an undisclosed copy.
COMMON = (
    "authority-graph", "recovery-graph", "agent-exclusion", "audit-isolation",
    "original-clause-reconciliation", "isolated-environment", "copy-prevention",
    "owner-availability", "disposal-plan", "complete-selection", "alternate-issuance-excluded",
    "owner-unavailable-stop", "last-key-containment", "format-compatibility",
    "launcher-manifest", "service-manifest", "key-policy-hold", "scp-hold",
    "rcp-hold", "independent-source-review",
) + tuple("contain-" + action for action in ACTIONS)


def controls(domain):
    check(type(domain) is str and domain in DOMAINS)
    extra = ("host-read-only",) if domain == "Host" else (
        "exclusive-broker", "read-fence", "write-fence", "verify-fence")
    return COMMON + extra


def tick(value):
    return type(value) is int and value >= 0


def valid(plan):
    return (type(plan) is Plan and type(plan.domain) is str and plan.domain in DOMAINS
            and type(plan.owner) is str and plan.owner == "Nano"
            and plan.backup is False and plan.alternate is False
            and all(tick(x) and x > 0 for x in (
                plan.version, plan.release, plan.policy,
                plan.app_key_ref, plan.kms_ref, plan.manifest_ref))
            and all(tick(x) for x in (plan.start, plan.handling_end, plan.review_due,
                                      plan.replacement_due, plan.exception_end,
                                      plan.release_end, plan.material_end))
            and plan.start < plan.handling_end
            and plan.handling_end <= min(plan.review_due, plan.replacement_due)
            and max(plan.review_due, plan.replacement_due)
            < min(plan.exception_end, plan.release_end, plan.material_end))


def fresh_identity(plan, prior):
    """Prior is the complete ordered list of earlier plans in this domain."""
    if type(prior) is not tuple or len(prior) != plan.version - 1:
        return False
    last_start = -1
    for number, old in enumerate(prior, 1):
        if (not valid(old) or old.domain != plan.domain or old.version != number
                or not last_start < old.start < plan.start):
            return False
        last_start = old.start
    for field in ("app_key_ref", "kms_ref", "manifest_ref"):
        if len({getattr(item, field) for item in prior + (plan,)}) != plan.version:
            return False
    return True


def complete(plan, evidence, now):
    if type(evidence) is not tuple:
        return False
    pending = {(source, control) for source in ("control", "audit")
               for control in controls(plan.domain)}
    for item in evidence:
        if (type(item) is not Evidence or not valid(item.plan) or item.plan != plan
                or type(item.source) is not str or type(item.control) is not str
                or item.confirmed is not True or not tick(item.observed)
                or not tick(item.expires)
                or not plan.start <= item.observed <= now < item.expires
                or (item.source, item.control) not in pending):
            return False
        pending.remove((item.source, item.control))
    return not pending


# Counterfactual trace only. No event grants permission to enter this path.
TRACE = ((Event.EXPOSURE, "Nano"), (Event.DISPOSAL_REPORTED, "Nano"),
         (Event.PUBLIC_RECORD_REVIEWED, "Dottius"))


def assess(plan, evidence, history, *, now, watermark, prior):
    """Replay a trusted complete synthetic history for one version.

    A terminal loss requires retirement even if other evidence is incomplete.
    Retirement never certifies containment, disposal or permission to replace.
    """
    stop = Result.STOP_AND_RECONCILE
    if not valid(plan) or type(history) is not tuple:
        return stop
    if (any(type(row) is Record and valid(row.plan) and row.plan == plan
            and row.event is Event.MATERIAL_LOST for row in history)
            or any(tick(t) and t >= plan.material_end for t in (now, watermark))):
        return Result.RETIRE_VERSION
    if not fresh_identity(plan, prior):
        return stop
    if not tick(now) or not tick(watermark) or not plan.start <= watermark <= now:
        return stop
    if now >= min(plan.review_due, plan.replacement_due,
                  plan.exception_end, plan.release_end):
        return stop
    if not complete(plan, evidence, now):
        return stop if history else Result.DEFER
    if not history:
        return Result.OWNER_REVIEW_ONLY if now < plan.handling_end else Result.DEFER
    if len(history) != len(TRACE):
        return stop
    previous = plan.start - 1
    for row, (event, actor) in zip(history, TRACE):
        if (type(row) is not Record or not valid(row.plan) or row.plan != plan
                or row.event is not event or type(row.actor) is not str or row.actor != actor
                or not tick(row.tick) or not previous < row.tick <= now
                or row.tick >= plan.handling_end):
            return stop
        previous = row.tick
    if any(item.observed >= history[0].tick for item in evidence):
        return stop
    return Result.DISPOSAL_REVIEW_ONLY

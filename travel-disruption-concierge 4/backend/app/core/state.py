"""Explicit state machine for a recovery run.

Illegal transitions raise. This is what stops a retried or duplicated event
from dragging a finished run backwards.
"""
from __future__ import annotations

from app.models import RunState

TERMINAL_STATES = {
    RunState.COMPLETED,
    RunState.PARTIAL_SUCCESS,
    RunState.FAILED_NO_OPTIONS,
    RunState.FAILED,
}

ALLOWED: dict[RunState, set[RunState]] = {
    RunState.DETECTED: {RunState.SEARCHING, RunState.FAILED},
    RunState.SEARCHING: {RunState.FILTERING, RunState.FAILED_NO_OPTIONS, RunState.FAILED},
    RunState.FILTERING: {RunState.RANKING, RunState.FAILED_NO_OPTIONS, RunState.FAILED},
    RunState.RANKING: {RunState.REVALIDATING, RunState.FAILED_NO_OPTIONS, RunState.FAILED},
    RunState.REVALIDATING: {
        RunState.BOOKING,
        RunState.AWAITING_APPROVAL,
        RunState.REVALIDATING,
        RunState.FAILED_NO_OPTIONS,
        RunState.FAILED,
    },
    RunState.AWAITING_APPROVAL: {RunState.BOOKING, RunState.REVALIDATING, RunState.FAILED},
    RunState.BOOKING: {
        RunState.BOOKED,
        RunState.REVALIDATING,
        RunState.BOOKING,
        RunState.FAILED_NO_OPTIONS,
        RunState.FAILED,
    },
    RunState.BOOKED: {RunState.UPDATING_HOTEL, RunState.NOTIFYING, RunState.FAILED},
    RunState.UPDATING_HOTEL: {
        RunState.NOTIFYING,
        RunState.PARTIAL_SUCCESS,
        RunState.COMPLETED,
        RunState.FAILED,
    },
    RunState.NOTIFYING: {RunState.COMPLETED, RunState.PARTIAL_SUCCESS, RunState.FAILED},
    RunState.COMPLETED: set(),
    RunState.PARTIAL_SUCCESS: {RunState.UPDATING_HOTEL, RunState.COMPLETED},
    RunState.FAILED_NO_OPTIONS: set(),
    RunState.FAILED: set(),
}


class InvalidTransition(Exception):
    def __init__(self, current: RunState, target: RunState) -> None:
        super().__init__(f"Cannot move recovery run from {current.value} to {target.value}")
        self.current = current
        self.target = target


def can_transition(current: RunState, target: RunState) -> bool:
    return target in ALLOWED.get(current, set())


def assert_transition(current: RunState, target: RunState) -> None:
    if not can_transition(current, target):
        raise InvalidTransition(current, target)


def is_terminal(state: RunState) -> bool:
    return state in TERMINAL_STATES

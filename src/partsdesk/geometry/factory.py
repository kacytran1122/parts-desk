"""Chooses how parts are measured."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from partsdesk.geometry.base import PartView, SizeEstimate, SizeEstimator, SizeUnavailable
from partsdesk.geometry.qr_scale_estimator import QrScaleEstimator

UNEXPECTED = "The size could not be worked out from this photo."
log = logging.getLogger("partsdesk")


@dataclass(frozen=True)
class FirstSize:
    """Asks each estimator in turn, until one gives a size.

    A size is only an extra, so a mistake in an estimator is logged and does not cost the inspector the photo.
    """

    estimators: tuple[SizeEstimator, ...]

    def estimate(self, view: PartView) -> SizeEstimate:
        reasons: dict[str, str] = {}
        for estimator in self.estimators:
            name = type(estimator).__name__
            try:
                size = estimator.estimate(view)
            except SizeUnavailable as problem:
                reasons[name] = str(problem)
            except Exception:
                log.exception("%s failed.", name)
                reasons[name] = UNEXPECTED
            else:
                for skipped, reason in reasons.items():  # the inspector only sees the method that worked
                    log.warning("%s gave no size: %s", skipped, reason)
                return size
        raise SizeUnavailable(" ".join(dict.fromkeys(reasons.values())))


def size_estimator() -> SizeEstimator:
    return FirstSize((QrScaleEstimator(),))

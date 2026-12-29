"""Everything measured about traffic in one counting period, apart from the counts themselves."""

from collections.abc import Sequence

from app.analytics.alerts import AlertMonitor, AlertSettings
from app.analytics.congestion import CongestionEstimator, CongestionSettings
from app.analytics.counting.counter import Crossing, Observation
from app.analytics.counting.geometry import Region
from app.analytics.features import TrafficFeatures
from app.analytics.quality import Issue, QualityMonitor
from app.analytics.speed import Calibration, SpeedEstimator
from app.vision.types import CameraPose


class TrafficIntelligence:
    def __init__(
        self,
        regions: Sequence[Region] = (),
        calibration: Calibration | None = None,
        congestion: CongestionSettings | None = None,
        alerts: AlertSettings | None = None,
    ) -> None:
        self._has_region = bool(regions)
        self.features = TrafficFeatures(regions)
        self.quality = QualityMonitor()
        self.congestion = CongestionEstimator(congestion or CongestionSettings())
        self.speed = SpeedEstimator(calibration)
        self.alerts = AlertMonitor(alerts or AlertSettings())
        self.captured_ms: float | None = None
        self.samples = 0  # increases whenever the slower figures were worked out again

    def update(
        self,
        now: float,
        observations: Sequence[Observation],
        crossings: Sequence[Crossing],
        aspect: float,
        pose: CameraPose | None,
    ) -> None:
        """Add one frame, later than the last."""
        if self.captured_ms is not None and now <= self.captured_ms:
            return
        self.captured_ms = now
        sampled, seen, missed = self.features.update(now, observations, aspect)
        self.quality.update(now, seen, missed, aspect, pose)
        issues = self.quality.issues()
        problem = self.congestion.blocked(now, issues)
        self.speed.update(now, crossings, issues)
        if sampled:
            self._judge(now, problem)

    def failed(self, now: float) -> None:
        """A frame that could not be analysed. When most fail, earlier results stop applying."""
        self.quality.failed(now)
        problem = self.congestion.blocked(now, self.quality.issues())
        if problem is Issue.DETECTION_FAILING:
            self._judge(now, problem)

    @property
    def issues(self) -> list[Issue]:
        """Everything worth telling the visitor, the most important first."""
        found = set(self.quality.issues())
        if self.speed.calibration is None:
            found.add(Issue.NOT_CALIBRATED)
        if not self._has_region:
            found.add(Issue.NO_REGION)
        return [issue for issue in Issue if issue in found]

    def forget_vehicles(self) -> None:
        """Drop everything tied to a temporary vehicle ID. The results stay."""
        self.features.forget_vehicles()
        self.speed.forget_vehicles()

    def _judge(self, now: float, problem: Issue | None) -> None:
        self.samples += 1
        measured = self.features.averages(
            self.congestion.settings.window_ms, self.congestion.usable_since
        )
        found = self.congestion.update(
            now, measured, problem, self._has_region, self.features.any_vehicle
        )
        self.alerts.update(now, found.level)

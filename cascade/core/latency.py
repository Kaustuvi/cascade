"""Detection latency estimation for silent corruption predictions.

This module implements heuristic-based latency estimation — no LLM calls are made.
It estimates how long a SILENT_CORRUPTION would remain undetected based on consumer type,
assertions, active viewers, and freshness SLAs.

Requirements: 4.1, 4.2, 4.3, 4.4, 4.5
"""

from __future__ import annotations

from cascade.models.schemas import (
    DetectionLatency,
    DownstreamEntity,
    EntityDetails,
    ImpactClassification,
    ImpactPrediction,
    LatencyCategory,
)


class DetectionLatencyEstimator:
    """Estimates detection latency for silent corruption predictions.

    This estimator applies heuristic rules based on consumer metadata to predict
    how long a silent data quality issue would persist before detection.

    Heuristic matrix:
    | Consumer type       | Has assertions? | active_viewers? | has_freshness_sla? | Result                          |
    |---------------------|-----------------|-----------------|---------------------|---------------------------------|
    | dashboard           | any             | True            | any                 | SHORT (4h), confidence=high     |
    | dashboard           | any             | False/unknown   | any                 | MEDIUM (72h), confidence=medium |
    | dataset/dataJob     | True            | any             | any                 | IMMEDIATE (1h), confidence=high |
    | dataset/dataJob     | False           | any             | True                | SHORT (12h), confidence=medium  |
    | dataset/dataJob     | False           | any             | False               | LONG (168h), confidence=low     |
    | mlModel             | any             | any             | any                 | LONG (336h), confidence=low     |
    | any (fallback)      | any             | any             | any                 | MEDIUM (48h), confidence=low    |
    """

    def estimate(
        self,
        consumer: DownstreamEntity,
        details: EntityDetails,
        classification: ImpactClassification,
    ) -> DetectionLatency | None:
        """Estimate detection latency for a single consumer and classification.

        Returns None if classification is not SILENT_CORRUPTION.

        Args:
            consumer: The downstream entity (provides type and platform info).
            details: Full entity metadata including assertions, viewers, and SLA.
            classification: The impact classification for this prediction.

        Returns:
            DetectionLatency if classification is SILENT_CORRUPTION, otherwise None.
        """
        if classification != ImpactClassification.SILENT_CORRUPTION:
            return None

        return self._apply_heuristics(consumer, details)

    def estimate_for_prediction(
        self,
        prediction: ImpactPrediction,
        details: EntityDetails,
    ) -> ImpactPrediction:
        """Add detection latency to a single prediction (legacy helper).

        Only applies to SILENT_CORRUPTION. For other classifications, returns
        the prediction unchanged.

        Args:
            prediction: The impact prediction to enhance with latency data.
            details: Full entity metadata for the consumer.

        Returns:
            Updated prediction with detection_latency populated (or unchanged).
        """
        if prediction.classification != ImpactClassification.SILENT_CORRUPTION:
            return prediction

        # Build a minimal consumer stub from prediction fields
        consumer = DownstreamEntity(
            urn=prediction.consumer_urn,
            name=prediction.consumer_name,
            type=prediction.consumer_type,
            platform=details.platform,
            depth=1,
        )
        latency = self._apply_heuristics(consumer, details)
        return prediction.model_copy(update={"detection_latency": latency})

    def estimate_all(
        self,
        predictions: list[ImpactPrediction],
        details_map: dict[str, EntityDetails],
    ) -> list[ImpactPrediction]:
        """Apply latency estimation to all predictions (legacy helper).

        Args:
            predictions: List of impact predictions to enhance.
            details_map: Dictionary mapping consumer URN to EntityDetails.

        Returns:
            List of predictions with detection latency populated where applicable.
        """
        return [
            self.estimate_for_prediction(
                p,
                details_map.get(
                    p.consumer_urn,
                    EntityDetails(
                        urn=p.consumer_urn,
                        name=p.consumer_name,
                        type=p.consumer_type,
                        platform="unknown",
                    ),
                ),
            )
            for p in predictions
        ]

    # ------------------------------------------------------------------
    # Core heuristic logic
    # ------------------------------------------------------------------

    def _apply_heuristics(
        self,
        consumer: DownstreamEntity,
        details: EntityDetails,
    ) -> DetectionLatency:
        """Apply the heuristic decision matrix to produce a DetectionLatency.

        Decision matrix:
        - mlModel → LONG (336h), confidence=low
        - dashboard + active_viewers=True → SHORT (4h), confidence=high
        - dashboard + active_viewers=False → MEDIUM (72h), confidence=medium
        - dataset/dataJob + assertions → IMMEDIATE (1h), confidence=high
        - dataset/dataJob + no assertions + freshness_sla → SHORT (12h), confidence=medium
        - dataset/dataJob + no assertions + no sla → LONG (168h), confidence=low
        - fallback → MEDIUM (48h), confidence=low

        Args:
            consumer: Downstream entity with type information.
            details: Full entity metadata.

        Returns:
            DetectionLatency for the consumer.
        """
        consumer_type = (consumer.type or "").lower()
        has_assertions = bool(details.assertions)
        has_sla = details.has_freshness_sla
        active_viewers = details.active_viewers

        # ------------------------------------------------------------------
        # ML Model — long until next evaluation cycle
        # ------------------------------------------------------------------
        if "mlmodel" in consumer_type or "ml_model" in consumer_type:
            return DetectionLatency(
                category=LatencyCategory.LONG,
                estimated_hours=336,  # ~2 weeks
                confidence="low",
                reasoning=(
                    "ML model consumers are only monitored during scheduled evaluation "
                    "cycles. Silent data corruption may go unnoticed for weeks until "
                    "model performance metrics degrade measurably."
                ),
                detection_mechanism="Model performance degradation detected during next evaluation cycle",
            )

        # ------------------------------------------------------------------
        # Dashboard — split by active viewers
        # ------------------------------------------------------------------
        if "dashboard" in consumer_type:
            if active_viewers:
                return DetectionLatency(
                    category=LatencyCategory.SHORT,
                    estimated_hours=4,
                    confidence="high",
                    reasoning=(
                        "This dashboard has active viewers who regularly inspect metrics. "
                        "Incorrect figures will likely be noticed within a few hours of "
                        "the next scheduled refresh."
                    ),
                    detection_mechanism="Active dashboard viewers will notice incorrect metrics",
                )
            else:
                return DetectionLatency(
                    category=LatencyCategory.MEDIUM,
                    estimated_hours=72,
                    confidence="medium",
                    reasoning=(
                        "No confirmed active viewers for this dashboard. Silent corruption "
                        "may persist for days until someone opens the dashboard and notices "
                        "anomalous data."
                    ),
                    detection_mechanism="Periodic data review or ad-hoc query will surface the anomaly",
                )

        # ------------------------------------------------------------------
        # Dataset / dataJob (pipeline) — split by assertions and SLA
        # ------------------------------------------------------------------
        if consumer_type in ("dataset", "datajob", "dataflow", "data_job"):
            if has_assertions:
                return DetectionLatency(
                    category=LatencyCategory.IMMEDIATE,
                    estimated_hours=1,
                    confidence="high",
                    reasoning=(
                        "This pipeline consumer has data quality assertions configured in "
                        "DataHub. The assertions will fail on the next pipeline run, "
                        "immediately surfacing the silent corruption."
                    ),
                    detection_mechanism="Data quality assertion will fail on next pipeline run",
                )
            elif has_sla:
                return DetectionLatency(
                    category=LatencyCategory.SHORT,
                    estimated_hours=12,
                    confidence="medium",
                    reasoning=(
                        "No assertions are configured, but a data freshness SLA is defined "
                        "for this consumer. A freshness breach will trigger an alert within "
                        "the SLA window."
                    ),
                    detection_mechanism="Freshness SLA breach will trigger alert within SLA window",
                )
            else:
                return DetectionLatency(
                    category=LatencyCategory.LONG,
                    estimated_hours=168,  # 1 week
                    confidence="low",
                    reasoning=(
                        "This pipeline consumer has no data quality assertions and no "
                        "freshness SLA. Silent corruption will only surface during "
                        "scheduled audits or when an incident investigation traces "
                        "incorrect downstream results back to the source."
                    ),
                    detection_mechanism="Failure will only surface during scheduled audits or incident investigation",
                )

        # ------------------------------------------------------------------
        # Fallback — unknown consumer type
        # ------------------------------------------------------------------
        return DetectionLatency(
            category=LatencyCategory.MEDIUM,
            estimated_hours=48,
            confidence="low",
            reasoning=(
                "Consumer type is unrecognised or insufficient metadata is available to "
                "make a more precise estimate. A medium latency of ~2 days is assumed "
                "based on typical periodic data review cadences."
            ),
            detection_mechanism="Periodic data review or ad-hoc query will surface the anomaly",
        )

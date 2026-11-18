"""Safe serialization for the onboarding graph's typed checkpoint state."""

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer


def onboarding_checkpoint_serializer() -> JsonPlusSerializer:
    return JsonPlusSerializer(
        allowed_msgpack_modules=[
            ("ekyc.contracts.check", "CheckResult"),
            ("ekyc.contracts.planner", "PlannerAction"),
        ]
    )

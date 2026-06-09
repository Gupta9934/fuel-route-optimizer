"""DRF serializers for request validation."""

from rest_framework import serializers


class RouteRequestSerializer(serializers.Serializer):
    """POST /api/route/ ka input."""

    start = serializers.CharField(
        max_length=200,
        trim_whitespace=True,
        help_text='Start location, e.g. "New York, NY" or a full address.',
    )
    finish = serializers.CharField(
        max_length=200,
        trim_whitespace=True,
        help_text='Finish location, e.g. "Los Angeles, CA".',
    )

    def validate_start(self, v: str) -> str:
        if not v.strip():
            raise serializers.ValidationError("Start location cannot be empty.")
        return v.strip()

    def validate_finish(self, v: str) -> str:
        if not v.strip():
            raise serializers.ValidationError("Finish location cannot be empty.")
        return v.strip()

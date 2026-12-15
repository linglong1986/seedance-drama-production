"""Limits for one generation at the current production entry, not episode or reference lengths."""
MAX_CLIP_SECONDS = 30
# Entry-specific lower bounds. Generic planning may describe shorter editorial beats.
MIN_CLIP_SECONDS = {"seedance_2_5": 4, "generic": 0}


def minimum_duration(profile):
    if not isinstance(profile, str) or profile not in MIN_CLIP_SECONDS:
        raise ValueError("invalid_duration_profile")
    return MIN_CLIP_SECONDS[profile]

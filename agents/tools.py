"""
Agent tools for the FitCoach AI system.
"""
import json
import logging
import os
import re

from langchain_core.tools import tool

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Tavily YouTube video search
# ---------------------------------------------------------------------------

def _extract_video_id(url: str) -> str:
    """Extract YouTube video ID from a URL."""
    patterns = [
        r"(?:v=|youtu\.be/|embed/|shorts/)([A-Za-z0-9_-]{11})",
    ]
    for pat in patterns:
        m = re.search(pat, url)
        if m:
            return m.group(1)
    return ""


def _tavily_search_youtube(query: str, api_key: str, max_results: int = 4) -> list:
    """Use Tavily to search YouTube and return structured video objects."""
    from tavily import TavilyClient  # type: ignore

    client = TavilyClient(api_key=api_key)

    # Target YouTube with site: prefix so results are real watch URLs
    youtube_query = f"site:youtube.com {query}"
    response = client.search(
        query=youtube_query,
        search_depth="basic",
        max_results=max_results,
        include_domains=["youtube.com"],
    )

    videos = []
    seen_ids = set()
    for result in response.get("results", []):
        url = result.get("url", "")
        # Only keep actual watch URLs (not playlists, channels, etc.)
        if "watch?v=" not in url and "youtu.be/" not in url:
            continue
        vid_id = _extract_video_id(url)
        if not vid_id or vid_id in seen_ids:
            continue
        seen_ids.add(vid_id)

        title = result.get("title", "Untitled")
        # Clean up common YouTube title noise
        title = re.sub(r"\s*[-|]\s*YouTube\s*$", "", title, flags=re.IGNORECASE).strip()

        thumbnail = f"https://i.ytimg.com/vi/{vid_id}/hqdefault.jpg"
        watch_url = f"https://www.youtube.com/watch?v={vid_id}"

        # Try to parse channel name from content snippet
        content = result.get("content", "")
        channel = "YouTube"
        ch_match = re.search(r"(?:by|channel|•)\s+([A-Za-z0-9 &'._-]{3,40})", content)
        if ch_match:
            channel = ch_match.group(1).strip()

        videos.append({
            "title": title,
            "url": watch_url,
            "thumbnail": thumbnail,
            "channel": channel,
            "duration": "N/A",
            "views": "",
        })

        if len(videos) >= max_results:
            break

    return videos


@tool
def search_youtube_videos(query: str) -> str:
    """Search YouTube for fitness and workout videos related to a query using Tavily.

    Args:
        query: A concise search query for YouTube (e.g. "beginner chest workout home",
               "keto meal prep", "yoga for weight loss").

    Returns:
        JSON string containing a list of video objects with title, url, thumbnail,
        channel, and duration fields.
    """
    api_key = os.environ.get("TAVILY_API_KEY", "")
    if not api_key:
        logger.warning("TAVILY_API_KEY not set — skipping YouTube search")
        return json.dumps([])

    try:
        videos = _tavily_search_youtube(query, api_key, max_results=4)
        logger.info("Tavily YouTube search returned %d results for: %s", len(videos), query)
        return json.dumps(videos)
    except Exception as exc:
        logger.warning("Tavily YouTube search failed: %s", exc)
        return json.dumps([])



@tool
def calculate_fitness_metrics(
    weight_kg: float,
    height_cm: float,
    age: int,
    gender: str,
    activity_level: str,
) -> str:
    """Calculate key fitness metrics for a user.

    Args:
        weight_kg: Body weight in kilograms.
        height_cm: Height in centimetres.
        age: Age in years.
        gender: 'male' or 'female'.
        activity_level: One of sedentary | light | moderate | active | very_active.

    Returns:
        JSON string with bmi, bmi_category, bmr, tdee, and caloric_goal fields.
    """
    try:
        h = height_cm / 100
        bmi = round(weight_kg / (h * h), 1)
        if bmi < 18.5:
            bmi_cat = "Underweight"
        elif bmi < 25:
            bmi_cat = "Normal weight"
        elif bmi < 30:
            bmi_cat = "Overweight"
        else:
            bmi_cat = "Obese"

        if gender.lower() in ("male", "m"):
            bmr = 10 * weight_kg + 6.25 * height_cm - 5 * age + 5
        else:
            bmr = 10 * weight_kg + 6.25 * height_cm - 5 * age - 161

        multipliers = {
            "sedentary": 1.2,
            "light": 1.375,
            "moderate": 1.55,
            "active": 1.725,
            "very_active": 1.9,
        }
        tdee = round(bmr * multipliers.get(activity_level.lower(), 1.55))

        return json.dumps({
            "bmi": bmi,
            "bmi_category": bmi_cat,
            "bmr": round(bmr),
            "tdee": tdee,
            "ideal_weight_range_kg": {
                "min": round(18.5 * h * h, 1),
                "max": round(24.9 * h * h, 1),
            },
        })
    except Exception as exc:
        return json.dumps({"error": str(exc)})

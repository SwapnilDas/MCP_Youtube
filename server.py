"""
youtube_mcp - An MCP server that lets Claude search YouTube and look up
details (views, likes, description, duration) for a specific video.

Requires a YouTube Data API v3 key in MCP_Youtube/.env as YOUTUBE_API_KEY,
or set that environment variable before running this server.
"""

import os
import re
import json
from pathlib import Path

import httpx
from dotenv import load_dotenv
from pydantic import BaseModel, Field, ConfigDict
from mcp.server.fastmcp import FastMCP
from youtube_transcript_api import YouTubeTranscriptApi
from youtube_transcript_api._errors import TranscriptsDisabled, NoTranscriptFound

# Load .env from this file's directory (works even when cwd differs, e.g. Claude Desktop).
_ENV_FILE = Path(__file__).resolve().parent / ".env"
load_dotenv(_ENV_FILE)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

YOUTUBE_API_KEY = os.environ.get("YOUTUBE_API_KEY")
YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"

if not YOUTUBE_API_KEY:
    raise ValueError(
        "YOUTUBE_API_KEY is not set. Add it to .env in the same folder as "
        "server.py, or export it as an environment variable. "
        "Get a free API key from Google Cloud Console (YouTube Data API v3)."
    )

# Create the MCP server. The name "swap_ai_youtube_mcp" is what shows up
# when Claude lists which servers/tools it has access to.
mcp = FastMCP("Swap_AI_youtube_mcp")


# ---------------------------------------------------------------------------
# Shared helper: make a GET request to the YouTube Data API
# ---------------------------------------------------------------------------

async def _youtube_get(endpoint: str, params: dict) -> dict:
    """Send a GET request to the YouTube Data API and return parsed JSON.

    All tools funnel through this function so the API key, base URL,
    and error handling only need to be written once.
    """
    # Every YouTube API call needs the API key attached as a query parameter.
    params = {**params, "key": YOUTUBE_API_KEY}
    url = f"{YOUTUBE_API_BASE}/{endpoint}"

    async with httpx.AsyncClient(timeout=30.0) as client:
        try:
            response = await client.get(url, params=params)
            response.raise_for_status()  # raises an exception on 4xx/5xx
            return response.json()
        except httpx.HTTPStatusError as e:
            status = e.response.status_code
            if status == 403:
                raise RuntimeError(
                    "YouTube API request was rejected (403). This usually means "
                    "your API key is invalid, the YouTube Data API isn't enabled "
                    "for your Google Cloud project, or you've hit your daily quota."
                )
            elif status == 400:
                raise RuntimeError(f"Bad request to YouTube API: {e.response.text}")
            raise RuntimeError(f"YouTube API returned status {status}")
        except httpx.TimeoutException:
            raise RuntimeError("Request to YouTube API timed out. Please try again.")


def _format_duration(iso_duration: str) -> str:
    """Convert an ISO 8601 duration like 'PT1H2M3S' into '1:02:03'."""
    match = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso_duration)
    if not match:
        return iso_duration

    hours, minutes, seconds = (int(g) if g else 0 for g in match.groups())
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


# ---------------------------------------------------------------------------
# Tool 1: search_videos
# ---------------------------------------------------------------------------

class SearchVideosInput(BaseModel):
    """Input parameters for youtube_search_videos."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    query: str = Field(
        ...,
        description="Search keywords, e.g. 'python tutorial for beginners'",
        min_length=1,
        max_length=200,
    )
    max_results: int = Field(
        default=5,
        description="Number of results to return (1-25)",
        ge=1,
        le=25,
    )
    order: str = Field(
        default="relevance",
        description="Sort order: 'relevance', 'date', 'viewCount', or 'rating'",
    )


@mcp.tool(
    name="youtube_search_videos",
    annotations={
        "title": "Search YouTube Videos",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def youtube_search_videos(params: SearchVideosInput) -> str:
    """Search YouTube for videos matching a query.

    Args:
        params (SearchVideosInput):
            - query (str): search keywords
            - max_results (int): how many results to return (1-25)
            - order (str): 'relevance', 'date', 'viewCount', or 'rating'

    Returns:
        str: JSON object containing the query, result count, and a list of
             videos. Each video includes video_id, title, channel,
             published_at, description, and url.
    """
    data = await _youtube_get(
        "search",
        {
            "part": "snippet",
            "q": params.query,
            "type": "video",
            "maxResults": params.max_results,
            "order": params.order,
        },
    )

    results = []
    for item in data.get("items", []):
        snippet = item["snippet"]
        video_id = item["id"]["videoId"]
        results.append(
            {
                "video_id": video_id,
                "title": snippet["title"],
                "channel": snippet["channelTitle"],
                "published_at": snippet["publishedAt"],
                "description": snippet["description"],
                "url": f"https://www.youtube.com/watch?v={video_id}",
            }
        )

    return json.dumps(
        {"query": params.query, "count": len(results), "results": results},
        indent=2,
    )


# ---------------------------------------------------------------------------
# Tool 2: get_video_details
# ---------------------------------------------------------------------------

class GetVideoDetailsInput(BaseModel):
    """Input parameters for youtube_get_video_details."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    video_id: str = Field(
        ...,
        description=(
            "The YouTube video ID, e.g. 'dQw4w9WgXcQ' "
            "(the part after 'v=' in a youtube.com/watch?v=... URL)"
        ),
        min_length=1,
        max_length=20,
    )


@mcp.tool(
    name="youtube_get_video_details",
    annotations={
        "title": "Get YouTube Video Details",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def youtube_get_video_details(params: GetVideoDetailsInput) -> str:
    """Get detailed information about a single YouTube video.

    Args:
        params (GetVideoDetailsInput):
            - video_id (str): the YouTube video ID

    Returns:
        str: JSON object with title, channel, description, duration,
             view_count, like_count, comment_count, published_at, and url.
             Returns a JSON object with an "error" key if the video ID
             does not exist.
    """
    data = await _youtube_get(
        "videos",
        {
            "part": "snippet,statistics,contentDetails",
            "id": params.video_id,
        },
    )

    items = data.get("items", [])
    if not items:
        return json.dumps({"error": f"No video found with ID '{params.video_id}'"})

    video = items[0]
    snippet = video["snippet"]
    stats = video.get("statistics", {})
    content = video.get("contentDetails", {})

    result = {
        "video_id": params.video_id,
        "title": snippet["title"],
        "channel": snippet["channelTitle"],
        "published_at": snippet["publishedAt"],
        "description": snippet["description"],
        "duration": _format_duration(content.get("duration", "")),
        "view_count": int(stats.get("viewCount", 0)),
        "like_count": int(stats.get("likeCount", 0)),
        "comment_count": int(stats.get("commentCount", 0)),
        "url": f"https://www.youtube.com/watch?v={params.video_id}",
    }

    return json.dumps(result, indent=2)


# ---------------------------------------------------------------------------
# Tool 3: get_transcript
# ---------------------------------------------------------------------------

class GetTranscriptInput(BaseModel):
    """Input parameters for youtube_get_transcript."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    video_id: str = Field(
        ...,
        description=(
            "The YouTube video ID, e.g. 'dQw4w9WgXcQ' "
            "(the part after 'v=' in a youtube.com/watch?v=... URL)"
        ),
        min_length=1,
        max_length=20,
    )
    language: str = Field(
        default="en",
        description="Language code for the transcript (e.g. 'en', 'es', 'fr'). Defaults to English.",
    )


@mcp.tool(
    name="youtube_get_transcript",
    annotations={
        "title": "Get YouTube Video Transcript",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": True,
    },
)
async def youtube_get_transcript(params: GetTranscriptInput) -> str:
    """Get the transcript for a YouTube video.

    Args:
        params (GetTranscriptInput):
            - video_id (str): the YouTube video ID
            - language (str): language code (default: 'en')

    Returns:
        str: JSON object with video_id, transcript as plain text,
             and language. Returns a JSON object with an "error" key
             if transcripts are not available.
    """
    try:
        transcript_data = YouTubeTranscriptApi.get_transcript(
            params.video_id, languages=[params.language]
        )
        transcript_text = " ".join(item["text"] for item in transcript_data)

        return json.dumps(
            {
                "video_id": params.video_id,
                "language": params.language,
                "transcript": transcript_text,
            },
            indent=2,
        )
    except NoTranscriptFound:
        return json.dumps(
            {
                "error": f"No transcript found for video '{params.video_id}' in language '{params.language}'"
            }
        )
    except TranscriptsDisabled:
        return json.dumps(
            {
                "error": f"Transcripts are disabled for video '{params.video_id}'"
            }
        )
    except Exception as e:
        return json.dumps(
            {
                "error": f"Failed to fetch transcript: {str(e)}"
            }
        )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    # "stdio" transport - Claude Desktop starts this script as a subprocess
    # and talks to it over stdin/stdout. This is the default for mcp.run().
    mcp.run()

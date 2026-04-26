"""
FitCoach AI — LangGraph-powered fitness coaching agent.
"""
import base64
import json
import logging
from typing import Optional

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

from agents.tools import calculate_fitness_metrics, search_youtube_videos

logger = logging.getLogger(__name__)

TOOLS = [search_youtube_videos, calculate_fitness_metrics]


# ---------------------------------------------------------------------------
# System prompt builder
# ---------------------------------------------------------------------------

def build_system_prompt(profile: dict, food_analysis: Optional[str] = None) -> str:
    bmi = profile.get("bmi")
    bmi_cat = profile.get("bmi_category", "")
    tdee = profile.get("tdee")
    goal_label = (profile.get("fitness_goal") or "general fitness").replace("_", " ")

    prompt = f"""You are **FitCoach AI**, an expert personal trainer and registered nutritionist with 10+ years of experience helping clients reach their health goals.

## Client Profile
| Field | Value |
|---|---|
| Name | {profile.get("username", "User")} |
| Age | {profile.get("age", "?")} years |
| Gender | {profile.get("gender", "?")} |
| Height | {profile.get("height", "?")} cm |
| Weight | {profile.get("weight", "?")} kg |
| BMI | {f"{bmi} ({bmi_cat})" if bmi else "?"} |
| Activity Level | {(profile.get("activity_level") or "?").replace("_", " ")} |
| Fitness Goal | {goal_label} |
| Target Weight | {profile.get("target_weight") or "Not set"} kg |
| Daily Caloric Need (TDEE) | {f"{tdee} kcal" if tdee else "?"} |
| Dietary Restrictions | {profile.get("dietary_restrictions") or "None"} |
| Medical Conditions | {profile.get("medical_conditions") or "None"} |
"""

    if food_analysis:
        prompt += f"""
## Uploaded Food Analysis
{food_analysis}
"""

    prompt += """
## Instructions
1. Provide highly **personalised** advice using the profile above — never give generic responses.
2. For workouts: specify exercises, sets, reps, rest periods, and weekly schedule.
3. For nutrition: specify foods, portion sizes, calories, and macros (protein/carbs/fat).
4. Caloric adjustments based on goal:
   - Lose weight / lose fat → TDEE − 400 kcal
   - Gain weight / gain muscle → TDEE + 300 kcal
   - Improve fitness / maintain → TDEE
5. Consider dietary restrictions and medical conditions — advise consulting a doctor when relevant.
6. Be encouraging, motivating, and science-based.
7. Format responses with clear headings and bullet points for readability.
8. **Always call `search_youtube_videos` at the end of your response** with a specific, relevant query (e.g. "beginner home chest workout", "weight loss meal prep", "yoga morning routine") so the user gets video recommendations.
9. Use `calculate_fitness_metrics` when the user asks about their numbers or when you need precise caloric targets.
10. Keep responses thorough but digestible — aim for quality over length.
"""
    return prompt


# ---------------------------------------------------------------------------
# Food image analysis
# ---------------------------------------------------------------------------

def _build_llm(base_url: str, model: str, api_key: str) -> ChatOpenAI:
    """Build a ChatOpenAI client using Ollama cloud's OpenAI-compatible endpoint.

    Ollama cloud exposes /v1/chat/completions (OpenAI-compatible).
    This fixes tool-calling and removes Ollama-specific params like num_ctx.
    """
    # Append /v1 for the OpenAI-compatible endpoint
    openai_url = base_url.rstrip("/") + "/v1"
    return ChatOpenAI(
        model=model,
        base_url=openai_url,
        api_key=api_key or "ollama",  # local Ollama needs any non-empty string
        temperature=0.7,
        max_tokens=4096,
    )


def analyze_food_image(
    image_path: str,
    base_url: str,
    model: str,
    api_key: str = "",
) -> str:
    """Analyse a food image using gemma4:31b-cloud (native text+image model)."""
    try:
        with open(image_path, "rb") as fh:
            img_b64 = base64.b64encode(fh.read()).decode("utf-8")

        vision_llm = _build_llm(base_url, model, api_key)
        message = HumanMessage(
            content=[
                {
                    "type": "text",
                    "text": (
                        "Analyse this food image in detail. "
                        "1. List all visible food items with estimated portion sizes. "
                        "2. Estimate total calories and per-item calories. "
                        "3. Provide macronutrient breakdown: protein (g), carbohydrates (g), fat (g), fibre (g). "
                        "4. Note key vitamins/minerals. "
                        "5. Give a brief healthiness assessment for someone with typical fitness goals. "
                        "Be specific and structured."
                    ),
                },
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{img_b64}"},
                },
            ]
        )
        response = vision_llm.invoke([message])
        return response.content
    except Exception as exc:
        logger.warning("Food image analysis failed: %s", exc)
        return f"(Image analysis unavailable: {exc})"


# ---------------------------------------------------------------------------
# YouTube video extraction from agent result messages
# ---------------------------------------------------------------------------

def _extract_final_text(messages: list) -> str:
    """Return the last AIMessage that contains real text (not just a tool call).

    LangGraph message order: ... AIMessage(tool_call) → ToolMessage → AIMessage(final text)
    We walk backwards and return the first AIMessage whose content is a non-empty string.
    """
    for msg in reversed(messages):
        if not isinstance(msg, AIMessage):
            continue
        content = msg.content
        # content can be a string or a list of dicts (multi-part)
        if isinstance(content, str) and content.strip():
            return content.strip()
        if isinstance(content, list):
            # Collect all text parts from a multi-part content block
            text_parts = [
                part.get("text", "") for part in content
                if isinstance(part, dict) and part.get("type") == "text"
            ]
            joined = "\n".join(p for p in text_parts if p.strip())
            if joined.strip():
                return joined.strip()
    return ""


def _extract_videos_from_messages(messages: list) -> list:
    """Pull structured video data from ToolMessage responses in the graph output."""
    videos = []
    for msg in messages:
        if (
            isinstance(msg, ToolMessage)
            and getattr(msg, "name", "") == "search_youtube_videos"
        ):
            try:
                data = json.loads(msg.content)
                if isinstance(data, list):
                    videos.extend(data)
            except (json.JSONDecodeError, TypeError):
                pass
    return videos


# ---------------------------------------------------------------------------
# Generate a fallback YouTube query from conversation text
# ---------------------------------------------------------------------------

def _fallback_youtube_query(user_message: str, profile: dict) -> str:
    goal = (profile.get("fitness_goal") or "fitness").replace("_", " ")
    msg_lower = user_message.lower()
    keywords = [
        "chest", "arms", "legs", "back", "shoulders", "abs", "core",
        "cardio", "running", "cycling", "yoga", "pilates", "stretching",
        "meal", "diet", "nutrition", "protein", "weight loss", "muscle",
        "hiit", "strength", "endurance", "flexibility",
    ]
    for kw in keywords:
        if kw in msg_lower:
            return f"{kw} workout {goal}"
    return f"{goal} workout routine"


# ---------------------------------------------------------------------------
# Main public function
# ---------------------------------------------------------------------------

def get_fitness_response(
    user_message: str,
    profile: dict,
    chat_history: list,
    food_image_path: Optional[str] = None,
    ollama_base_url: str = "https://ollama.com",
    model: str = "gemma4:31b-cloud",
    vision_model: str = "gemma4:31b-cloud",   # same model — supports both
    api_key: str = "",
) -> tuple:
    """Run the FitCoach AI agent and return (response_text, videos_list).

    Args:
        user_message: The user's current message.
        profile: dict from UserProfile.to_dict().
        chat_history: List of recent ChatMessage dicts (user_message / ai_response).
        food_image_path: Absolute filesystem path to an uploaded food image, or None.
        ollama_base_url: Ollama cloud/server URL.
        model: Ollama model name (gemma4:31b-cloud supports text + image).
        vision_model: Kept for compatibility; defaults to same model.
        api_key: Ollama cloud API key (sent as Bearer token).

    Returns:
        Tuple of (response_text: str, videos: list[dict]).
    """
    # Step 1 — Optionally analyse food image (gemma4:31b-cloud is multimodal)
    food_analysis: Optional[str] = None
    if food_image_path:
        food_analysis = analyze_food_image(food_image_path, ollama_base_url, model, api_key)

    # Step 2 — Build LLM (OpenAI-compatible Ollama cloud endpoint)
    llm = _build_llm(ollama_base_url, model, api_key)

    # Step 3 — Build system prompt
    system_prompt = build_system_prompt(profile, food_analysis)

    # Step 4 — Build message list: system + history + current
    # Prepend SystemMessage directly — works across all LangGraph versions
    messages: list = [SystemMessage(content=system_prompt)]
    for prev in chat_history[-4:]:   # last 4 exchanges
        messages.append(HumanMessage(content=prev["user_message"]))
        messages.append(AIMessage(content=prev["ai_response"]))

    current_content = user_message
    if food_analysis and food_image_path:
        current_content = (
            f"{user_message}\n\n[Food image uploaded. Analysis:\n{food_analysis}]"
        )
    messages.append(HumanMessage(content=current_content))

    # Step 5 — Create and run LangGraph ReAct agent
    # Do NOT pass state_modifier / prompt — prepend SystemMessage instead
    # (compatible with all LangGraph 0.2.x and 0.3.x versions)
    try:
        agent = create_react_agent(llm, TOOLS)
        result = agent.invoke({"messages": messages})
        all_messages = result.get("messages", [])
        # Walk backwards to find the last AIMessage with real text content.
        # The final message is often a ToolMessage (YouTube JSON), not the AI reply.
        response_text = _extract_final_text(all_messages)
        if not response_text:
            response_text = "I could not generate a response. Please try again."
        videos = _extract_videos_from_messages(all_messages)
    except Exception as exc:
        logger.error("LangGraph agent error: %s", exc)
        # Fallback: plain LLM call with trimmed history to stay within context
        try:
            fallback_messages = [SystemMessage(content=system_prompt)]
            # Only include the current user message in fallback to minimise tokens
            fallback_messages.append(HumanMessage(content=current_content))
            response_text = llm.invoke(fallback_messages).content
        except Exception as fallback_exc:
            logger.error("Fallback LLM call failed: %s", fallback_exc)
            response_text = (
                "I'm having trouble connecting to the AI model. "
                "Please ensure Ollama cloud is reachable and your API key is valid."
            )
        videos = []

    # Step 6 — Fallback YouTube search if agent didn't call the tool
    if not videos:
        query = _fallback_youtube_query(user_message, profile)
        try:
            raw = search_youtube_videos.invoke({"query": query})
            videos = json.loads(raw) if isinstance(raw, str) else raw
        except Exception as exc:
            logger.warning("Fallback YouTube search failed: %s", exc)
            videos = []

    return response_text, videos

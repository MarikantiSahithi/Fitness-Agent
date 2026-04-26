import os
import uuid
import json
import logging
from functools import wraps

from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from models import db, ChatMessage, UserProfile
from agents.fitness_agent import get_fitness_response

main_bp = Blueprint("main", __name__)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _allowed_file(filename: str) -> bool:
    allowed = current_app.config.get("ALLOWED_EXTENSIONS", {"png", "jpg", "jpeg", "gif", "webp"})
    return "." in filename and filename.rsplit(".", 1)[1].lower() in allowed


def profile_required(f):
    """Redirect to profile setup if the user hasn't completed their profile."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.profile or not current_user.profile.profile_complete:
            flash("Please complete your fitness profile first.", "info")
            return redirect(url_for("main.profile"))
        return f(*args, **kwargs)
    return decorated


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@main_bp.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    return render_template("index.html")


@main_bp.route("/dashboard")
@login_required
@profile_required
def dashboard():
    profile = current_user.profile
    recent_messages = (
        ChatMessage.query
        .filter_by(user_id=current_user.id)
        .order_by(ChatMessage.created_at.desc())
        .limit(5)
        .all()
    )
    return render_template("dashboard.html", profile=profile, recent_messages=recent_messages)


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------

@main_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    existing = current_user.profile

    if request.method == "POST":
        age = request.form.get("age", type=int)
        gender = request.form.get("gender", "")
        height = request.form.get("height", type=float)
        weight = request.form.get("weight", type=float)
        target_weight = request.form.get("target_weight", type=float)
        activity_level = request.form.get("activity_level", "")
        fitness_goal = request.form.get("fitness_goal", "")
        dietary_restrictions = request.form.get("dietary_restrictions", "").strip()
        medical_conditions = request.form.get("medical_conditions", "").strip()

        if not all([age, gender, height, weight, activity_level, fitness_goal]):
            flash("Please fill in all required fields.", "danger")
            return render_template("profile.html", profile=existing)

        if age < 10 or age > 120:
            flash("Please enter a valid age.", "danger")
            return render_template("profile.html", profile=existing)

        if height < 50 or height > 300:
            flash("Please enter a valid height in cm.", "danger")
            return render_template("profile.html", profile=existing)

        if weight < 20 or weight > 500:
            flash("Please enter a valid weight in kg.", "danger")
            return render_template("profile.html", profile=existing)

        if existing:
            p = existing
        else:
            p = UserProfile(user_id=current_user.id)
            db.session.add(p)

        p.age = age
        p.gender = gender
        p.height = height
        p.weight = weight
        p.target_weight = target_weight
        p.activity_level = activity_level
        p.fitness_goal = fitness_goal
        p.dietary_restrictions = dietary_restrictions or None
        p.medical_conditions = medical_conditions or None
        p.profile_complete = True

        db.session.commit()
        flash("Profile saved! Let's crush your goals! 🔥", "success")
        return redirect(url_for("main.dashboard"))

    return render_template("profile.html", profile=existing)


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------

@main_bp.route("/chat")
@login_required
@profile_required
def chat():
    history = (
        ChatMessage.query
        .filter_by(user_id=current_user.id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )
    return render_template("chat.html", profile=current_user.profile, history=history)


@main_bp.route("/api/chat", methods=["POST"])
@login_required
def api_chat():
    data = request.get_json(silent=True) or {}
    user_message = (data.get("message") or "").strip()
    image_path = data.get("image_path")  # relative path returned by upload endpoint

    if not user_message and not image_path:
        return jsonify({"error": "Message or image required."}), 400

    if not current_user.profile or not current_user.profile.profile_complete:
        return jsonify({"error": "Profile not complete."}), 403

    profile_dict = current_user.profile.to_dict()

    # Resolve absolute path for image
    abs_image_path = None
    if image_path:
        abs_image_path = os.path.join(current_app.root_path, "static", image_path.lstrip("/").removeprefix("static/"))
        if not os.path.isfile(abs_image_path):
            abs_image_path = None

    # Fetch recent history
    history_rows = (
        ChatMessage.query
        .filter_by(user_id=current_user.id)
        .order_by(ChatMessage.created_at.desc())
        .limit(6)
        .all()
    )
    history = [
        {"user_message": m.user_message, "ai_response": m.ai_response}
        for m in reversed(history_rows)
    ]

    # Call AI agent
    try:
        response_text, videos = get_fitness_response(
            user_message=user_message or "Please analyse my uploaded food image.",
            profile=profile_dict,
            chat_history=history,
            food_image_path=abs_image_path,
            ollama_base_url=current_app.config["OLLAMA_BASE_URL"],
            model=current_app.config["OLLAMA_MODEL"],
            api_key=current_app.config.get("OLLAMA_API_KEY", ""),
        )
    except Exception as exc:
        logger.error("Agent error: %s", exc)
        return jsonify({"error": "AI service unavailable. Check Ollama cloud connectivity and API key."}), 503

    # Persist message
    chat_msg = ChatMessage(
        user_id=current_user.id,
        user_message=user_message or "(image uploaded)",
        ai_response=response_text,
        image_path=image_path,
    )
    chat_msg.videos = videos
    db.session.add(chat_msg)
    db.session.commit()

    return jsonify({"response": response_text, "videos": videos, "message_id": chat_msg.id})


@main_bp.route("/api/upload-food", methods=["POST"])
@login_required
def upload_food():
    if "image" not in request.files:
        return jsonify({"error": "No image provided."}), 400

    file = request.files["image"]
    if file.filename == "" or not _allowed_file(file.filename):
        return jsonify({"error": "Invalid file type. Allowed: png, jpg, jpeg, gif, webp"}), 400

    upload_folder = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(upload_folder, exist_ok=True)

    ext = file.filename.rsplit(".", 1)[1].lower()
    unique_name = f"{current_user.id}_{uuid.uuid4().hex}.{ext}"
    safe_name = secure_filename(unique_name)
    save_path = os.path.join(upload_folder, safe_name)
    file.save(save_path)

    # Return a relative URL usable by the frontend
    relative_url = f"uploads/{safe_name}"
    return jsonify({"image_path": relative_url, "preview_url": f"/static/{relative_url}"})


@main_bp.route("/api/chat/history")
@login_required
def chat_history():
    rows = (
        ChatMessage.query
        .filter_by(user_id=current_user.id)
        .order_by(ChatMessage.created_at.asc())
        .all()
    )
    messages = []
    for m in rows:
        messages.append({
            "id": m.id,
            "user_message": m.user_message,
            "ai_response": m.ai_response,
            "image_path": m.image_path,
            "videos": m.videos,
            "created_at": m.created_at.isoformat(),
        })
    return jsonify(messages)


@main_bp.route("/api/clear-history", methods=["POST"])
@login_required
def clear_history():
    ChatMessage.query.filter_by(user_id=current_user.id).delete()
    db.session.commit()
    return jsonify({"success": True})

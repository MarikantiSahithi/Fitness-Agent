from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import json

db = SQLAlchemy()


class User(db.Model, UserMixin):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    profile = db.relationship("UserProfile", backref="user", uselist=False, lazy=True)
    messages = db.relationship("ChatMessage", backref="user", lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f"<User {self.username}>"


class UserProfile(db.Model):
    __tablename__ = "user_profiles"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)

    age = db.Column(db.Integer)
    gender = db.Column(db.String(20))
    height = db.Column(db.Float)       # cm
    weight = db.Column(db.Float)       # kg
    target_weight = db.Column(db.Float)
    activity_level = db.Column(db.String(50))
    # lose_weight | gain_weight | gain_muscle | lose_fat | improve_fitness | maintain
    fitness_goal = db.Column(db.String(100))
    dietary_restrictions = db.Column(db.Text)
    medical_conditions = db.Column(db.Text)
    profile_complete = db.Column(db.Boolean, default=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @property
    def bmi(self):
        if self.height and self.weight and self.height > 0:
            h = self.height / 100
            return round(self.weight / (h * h), 1)
        return None

    @property
    def bmi_category(self):
        b = self.bmi
        if b is None:
            return "Unknown"
        if b < 18.5:
            return "Underweight"
        if b < 25:
            return "Normal weight"
        if b < 30:
            return "Overweight"
        return "Obese"

    @property
    def tdee(self):
        """Total Daily Energy Expenditure via Mifflin-St Jeor."""
        if not all([self.age, self.gender, self.height, self.weight]):
            return None
        # BMR
        if self.gender.lower() in ("male", "m"):
            bmr = 10 * self.weight + 6.25 * self.height - 5 * self.age + 5
        else:
            bmr = 10 * self.weight + 6.25 * self.height - 5 * self.age - 161
        multipliers = {
            "sedentary": 1.2,
            "light": 1.375,
            "moderate": 1.55,
            "active": 1.725,
            "very_active": 1.9,
        }
        return round(bmr * multipliers.get(self.activity_level or "moderate", 1.55))

    def to_dict(self):
        return {
            "username": self.user.username if self.user else "",
            "age": self.age,
            "gender": self.gender,
            "height": self.height,
            "weight": self.weight,
            "target_weight": self.target_weight,
            "activity_level": self.activity_level,
            "fitness_goal": self.fitness_goal,
            "dietary_restrictions": self.dietary_restrictions,
            "medical_conditions": self.medical_conditions,
            "bmi": self.bmi,
            "bmi_category": self.bmi_category,
            "tdee": self.tdee,
        }

    def __repr__(self):
        return f"<UserProfile user_id={self.user_id}>"


class ChatMessage(db.Model):
    __tablename__ = "chat_messages"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    user_message = db.Column(db.Text, nullable=False)
    ai_response = db.Column(db.Text, nullable=False)
    image_path = db.Column(db.String(512))
    videos_json = db.Column(db.Text)   # JSON-encoded list of video dicts
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def videos(self):
        if self.videos_json:
            try:
                return json.loads(self.videos_json)
            except Exception:
                return []
        return []

    @videos.setter
    def videos(self, value):
        self.videos_json = json.dumps(value) if value else None

    def __repr__(self):
        return f"<ChatMessage id={self.id} user_id={self.user_id}>"

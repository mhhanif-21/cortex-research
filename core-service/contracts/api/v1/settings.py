from datetime import date
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field

class UserSettings(BaseModel):
    timezone: str = Field(..., description="User's timezone string, e.g. UTC or Asia/Jakarta")
    fetch_time: str = Field(..., description="Time to fetch papers, e.g. 08:00")
    notification_time: str = Field(..., description="Time to send notification, e.g. 09:00")
    reminder_time: str = Field(default="10:00", description="Time to send reminder, e.g. 10:00")
    generation_config: Optional[Dict[str, Any]] = Field(default=None, description="Report generation config")
    personalization_config: Optional[Dict[str, Any]] = Field(default=None, description="User personalization config")
    version: Optional[int] = Field(default=None, description="Concurrency version")

class UserSettingsPatch(BaseModel):
    timezone: Optional[str] = None
    fetch_time: Optional[str] = None
    notification_time: Optional[str] = None
    reminder_time: Optional[str] = None
    generation_config: Optional[Dict[str, Any]] = None
    personalization_config: Optional[Dict[str, Any]] = None
    base_version: Optional[int] = Field(default=None, description="Base version for conflict detection")


class GoalReplace(BaseModel):
    goal_text: str = Field(min_length=1, max_length=4000)


class CategoryStatePatch(BaseModel):
    is_locked: Optional[bool] = None
    archived: Optional[bool] = None


class TopicReplace(BaseModel):
    category_ids: list[str] = Field(min_length=1, max_length=30)


class TopicPlanCreate(BaseModel):
    start_date: date
    end_date: date
    category_ids: list[str] = Field(min_length=1, max_length=30)
    generation_config: Optional[Dict[str, int]] = None

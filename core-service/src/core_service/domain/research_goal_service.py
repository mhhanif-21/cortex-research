import uuid
from datetime import datetime, timezone
from core_service.domain.research_goal import ResearchGoal, ResearchGoalRepository

class ResearchGoalService:
    def __init__(self, repo: ResearchGoalRepository):
        self.repo = repo

    def set_goal(self, tenant_id: str, user_id: str, goal_text: str, current_time: datetime = None) -> ResearchGoal:
        if current_time is None:
            current_time = datetime.now(timezone.utc)
            
        active_goal = self.repo.get_active(tenant_id, user_id)
        
        new_version = 1
        if active_goal:
            if active_goal.goal_text == goal_text:
                return active_goal # No change
            
            # Archive old goal
            active_goal.archive(current_time)
            self.repo.save(active_goal)
            new_version = active_goal.version + 1

        new_goal = ResearchGoal(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            user_id=user_id,
            goal_text=goal_text,
            effective_from=current_time,
            effective_to=None,
            version=new_version
        )
        self.repo.save(new_goal)
        return new_goal

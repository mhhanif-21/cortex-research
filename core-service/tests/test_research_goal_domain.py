import pytest
from datetime import datetime, timezone
from core_service.domain.research_goal import MockResearchGoalRepository
from core_service.domain.research_goal_service import ResearchGoalService

def test_tc001_first_goal_save():
    repo = MockResearchGoalRepository()
    svc = ResearchGoalService(repo=repo)
    
    dt = datetime(2024, 1, 1, 10, 0, tzinfo=timezone.utc)
    goal = svc.set_goal("t1", "u1", "My first goal", current_time=dt)
    
    assert goal.version == 1
    assert goal.goal_text == "My first goal"
    assert goal.effective_from == dt
    assert goal.effective_to is None
    assert goal.is_active()
    
    active = repo.get_active("t1", "u1")
    assert active is not None
    assert active.id == goal.id

def test_tc002_replace_active_goal():
    repo = MockResearchGoalRepository()
    svc = ResearchGoalService(repo=repo)
    
    dt1 = datetime(2024, 1, 1, 10, 0, tzinfo=timezone.utc)
    goal1 = svc.set_goal("t1", "u1", "First goal", current_time=dt1)
    
    dt2 = datetime(2024, 1, 2, 10, 0, tzinfo=timezone.utc)
    goal2 = svc.set_goal("t1", "u1", "Second goal", current_time=dt2)
    
    # Old goal should be archived
    assert goal1.effective_to == dt2
    assert not goal1.is_active()
    
    # New goal should be active
    assert goal2.version == 2
    assert goal2.effective_from == dt2
    assert goal2.effective_to is None
    assert goal2.is_active()

def test_tc003_get_active_goal():
    repo = MockResearchGoalRepository()
    svc = ResearchGoalService(repo=repo)
    
    dt1 = datetime(2024, 1, 1, 10, 0, tzinfo=timezone.utc)
    goal1 = svc.set_goal("t1", "u1", "First goal", current_time=dt1)
    
    dt2 = datetime(2024, 1, 2, 10, 0, tzinfo=timezone.utc)
    goal2 = svc.set_goal("t1", "u1", "Second goal", current_time=dt2)
    
    active = repo.get_active("t1", "u1")
    assert active.id == goal2.id
    assert active.version == 2
    assert active.goal_text == "Second goal"

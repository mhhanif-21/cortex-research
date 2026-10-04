import pytest
from core_service.domain.category import Category
from core_service.domain.category_repository import MockCategoryRepository
from core_service.domain.category_service import CategoryService, CategoryAlreadyExistsError

def test_tc001_create_category():
    repo = MockCategoryRepository()
    svc = CategoryService(repo=repo)
    
    cat = svc.create_category("t1", "u1", "AI", "AI papers")
    assert cat.id is not None
    assert cat.name == "AI"
    assert not cat.is_locked
    assert not cat.is_archived()
    
    # Validation: unique name
    with pytest.raises(CategoryAlreadyExistsError):
        svc.create_category("t1", "u1", "ai", "Duplicate name")

def test_tc002_locked_excluded_from_similarity_list():
    repo = MockCategoryRepository()
    svc = CategoryService(repo=repo)
    
    cat1 = svc.create_category("t1", "u1", "AI", "AI papers")
    cat2 = svc.create_category("t1", "u1", "ML", "ML papers")
    
    svc.lock_category("t1", "u1", cat2.id)
    
    # AI is active unlocked, ML is active but locked
    unlocked = repo.get_active_unlocked("t1", "u1")
    assert len(unlocked) == 1
    assert unlocked[0].id == cat1.id
    
    all_active = repo.get_all_active("t1", "u1")
    assert len(all_active) == 2

def test_tc003_archived_hidden_from_active_choices():
    repo = MockCategoryRepository()
    svc = CategoryService(repo=repo)
    
    cat1 = svc.create_category("t1", "u1", "AI", "AI papers")
    svc.archive_category("t1", "u1", cat1.id)
    
    # Archived should not be active
    all_active = repo.get_all_active("t1", "u1")
    assert len(all_active) == 0
    
    unlocked = repo.get_active_unlocked("t1", "u1")
    assert len(unlocked) == 0
    
    # Unique name check allows creating a new one if the old is archived
    cat2 = svc.create_category("t1", "u1", "AI", "New AI papers")
    assert cat2.id != cat1.id

def test_tc004_archived_does_not_remove_historical_tag():
    repo = MockCategoryRepository()
    svc = CategoryService(repo=repo)
    
    cat1 = svc.create_category("t1", "u1", "AI", "AI papers")
    svc.archive_category("t1", "u1", cat1.id)
    
    # The record should still exist in the repository (soft delete)
    historical_cat = repo.get("t1", "u1", cat1.id)
    assert historical_cat is not None
    assert historical_cat.is_archived()
    # Meaning any historical paper tied to this ID can still resolve its name
    assert historical_cat.name == "AI"

from abc import ABC, abstractmethod
from typing import Optional, List
from core_service.domain.category import Category

class CategoryRepository(ABC):
    @abstractmethod
    def save(self, category: Category) -> None:
        pass

    @abstractmethod
    def get(self, tenant_id: str, user_id: str, category_id: str) -> Optional[Category]:
        pass

    @abstractmethod
    def get_by_name(self, tenant_id: str, user_id: str, name: str) -> Optional[Category]:
        pass

    @abstractmethod
    def get_all_active(self, tenant_id: str, user_id: str) -> List[Category]:
        pass

    @abstractmethod
    def get_active_unlocked(self, tenant_id: str, user_id: str) -> List[Category]:
        pass

class MockCategoryRepository(CategoryRepository):
    def __init__(self):
        self.categories = {}

    def save(self, category: Category) -> None:
        self.categories[(category.tenant_id, category.user_id, category.id)] = category

    def get(self, tenant_id: str, user_id: str, category_id: str) -> Optional[Category]:
        return self.categories.get((tenant_id, user_id, category_id))

    def get_by_name(self, tenant_id: str, user_id: str, name: str) -> Optional[Category]:
        for cat in self.categories.values():
            if cat.tenant_id == tenant_id and cat.user_id == user_id and cat.name.lower() == name.lower() and not cat.is_archived():
                return cat
        return None

    def get_all_active(self, tenant_id: str, user_id: str) -> List[Category]:
        active = []
        for cat in self.categories.values():
            if cat.tenant_id == tenant_id and cat.user_id == user_id and not cat.is_archived():
                active.append(cat)
        return active

    def get_active_unlocked(self, tenant_id: str, user_id: str) -> List[Category]:
        unlocked = []
        for cat in self.categories.values():
            if cat.tenant_id == tenant_id and cat.user_id == user_id and not cat.is_archived() and not cat.is_locked:
                unlocked.append(cat)
        return unlocked

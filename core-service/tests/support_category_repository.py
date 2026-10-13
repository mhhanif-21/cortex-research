from abc import ABC, abstractmethod
from typing import Optional, List
from tests.support_category import Category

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

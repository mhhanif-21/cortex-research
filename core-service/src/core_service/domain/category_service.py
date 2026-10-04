from typing import Optional
from datetime import datetime, timezone
import uuid
from core_service.domain.category import Category
from core_service.domain.category_repository import CategoryRepository

class CategoryAlreadyExistsError(Exception):
    def __init__(self, name: str):
        super().__init__(f"Active category with name '{name}' already exists.")

class CategoryNotFoundError(Exception):
    def __init__(self, category_id: str):
        super().__init__(f"Category not found: {category_id}")

class CategoryService:
    def __init__(self, repo: CategoryRepository):
        self.repo = repo

    def create_category(self, tenant_id: str, user_id: str, name: str, description: str) -> Category:
        existing = self.repo.get_by_name(tenant_id, user_id, name)
        if existing:
            raise CategoryAlreadyExistsError(name)

        category = Category(
            id=str(uuid.uuid4()),
            tenant_id=tenant_id,
            user_id=user_id,
            name=name,
            description=description
        )
        self.repo.save(category)
        return category

    def lock_category(self, tenant_id: str, user_id: str, category_id: str) -> Category:
        category = self.repo.get(tenant_id, user_id, category_id)
        if not category:
            raise CategoryNotFoundError(category_id)
        
        category.lock()
        self.repo.save(category)
        return category

    def archive_category(self, tenant_id: str, user_id: str, category_id: str) -> Category:
        category = self.repo.get(tenant_id, user_id, category_id)
        if not category:
            raise CategoryNotFoundError(category_id)
        
        category.archive(datetime.now(timezone.utc))
        self.repo.save(category)
        return category

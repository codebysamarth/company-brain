from typing import List, Any
from backend.app.models.governance import AuditChecklistItem

def calculate_completion_percentage(items: List[AuditChecklistItem]) -> int:
    """
    Calculate integer completion percentage for audit checklist items.
    Formula: round(completed_count / total_count * 100). Returns 0 if items is empty.
    """
    if not items:
        return 0
    completed_count = sum(1 for item in items if item.completion_status == "completed")
    return round((completed_count / len(items)) * 100)

def can_complete_item(item: AuditChecklistItem, all_items: List[AuditChecklistItem]) -> bool:
    """
    Enforce sequential dependency rules.
    If item.is_sequential is True, all preceding sequential items (lower item_order) must be completed.
    """
    if not item.is_sequential:
        return True
    
    preceding_sequential = [
        other for other in all_items
        if other.is_sequential and other.item_order < item.item_order
    ]
    return all(other.completion_status == "completed" for other in preceding_sequential)

def is_checklist_complete(items: List[AuditChecklistItem]) -> bool:
    """Check if all items in checklist are completed."""
    if not items:
        return False
    return all(item.completion_status == "completed" for item in items)

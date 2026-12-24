import { AuditChecklistItem } from "../../types/governance";

export function calculateCompletionPercentage(
  items: AuditChecklistItem[]
): number {
  if (items.length === 0) return 0;
  const completed = items.filter(
    (i) => i.completion_status === "completed"
  ).length;
  return Math.round((completed / items.length) * 100);
}

export function canCompleteItem(
  item: AuditChecklistItem,
  allItems: AuditChecklistItem[]
): boolean {
  if (!item.is_sequential) return true;

  // All preceding sequential items must be completed
  const precedingSequentialItems = allItems.filter(
    (i) => i.is_sequential && i.item_order < item.item_order
  );
  return precedingSequentialItems.every(
    (i) => i.completion_status === "completed"
  );
}

export function isChecklistComplete(items: AuditChecklistItem[]): boolean {
  if (items.length === 0) return false;
  return items.every((i) => i.completion_status === "completed");
}

type Item = { title?: string; name?: string; url?: string; path?: string };

/** Every step after an extraction re-sends its items; list each one once. */
export function addNewItems<T extends Item>(current: T[], incoming: T[]): T[] {
  const key = (item: T) => `${item.url ?? item.path ?? ""}|${item.title ?? item.name ?? ""}`;
  const byKey = new Map(current.map((item) => [key(item), item]));
  for (const item of incoming) byKey.set(key(item), item);
  return [...byKey.values()];
}

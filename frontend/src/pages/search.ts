import type { PersonRef } from "../types";

function normalized(name: string) {
  return name.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();
}

export type FilterOption = { value: string; label: string; code?: string; detail?: string };

export function matchingOptions(options: FilterOption[], query: string) {
  const words = normalized(query).split(/\s+/);
  return options.filter(({ label, code }) => {
    const text = normalized(label + " " + (code ?? ""));
    return words.every((word) => text.includes(word));
  });
}

export function searchPeople(people: PersonRef[], query: string) {
  const name = normalized(query);
  if (name.length < 2) return [];
  const parts = name.split(/\s+/);
  return people.filter((person) => {
    const fullName = normalized(person.full_name);
    return parts.every((part) => fullName.includes(part));
  });
}

import type { PersonRef } from "../../types";

function normalized(name: string) {
  return name.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();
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

/** Use the calendar date from the API, independent of the browser's time zone. */
export function formatDate(iso: string, withYear = true) {
  return new Date(iso).toLocaleDateString("en-GB", {
    timeZone: "UTC",
    day: "numeric",
    month: "short",
    year: withYear ? "numeric" : undefined,
  });
}

export function countLabel(count: number, singular: string, plural = singular + "s") {
  return `${count} ${count === 1 ? singular : plural}`;
}

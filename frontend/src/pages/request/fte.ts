/** Native arrows step from min. Keep the offset of a typed value such as 0.125. */
export function fteInputRange(value: number | null) {
  // Use thousandths so decimal rounding cannot shift the next step.
  const thousandths = Math.round(Math.max(0, value ?? 0) * 1000);
  const step = 100;
  return { min: (thousandths % step || step) / 1000, max: 1, step: step / 1000 };
}

/** Align a popup with its field and keep it reachable on narrow screens. */
export function positionMenu(menu: HTMLDivElement | null) {
  if (!menu || !menu.parentElement) return;
  const width = document.documentElement.clientWidth;
  const { right, height } = menu.getBoundingClientRect();
  const overflow = right - width + 10;
  if (overflow > 0) menu.style.left = `-${overflow}px`;
  if (menu.closest("dialog")) {
    // A scrollable dialog clips an absolutely positioned calendar or search field.
    const { left, width: menuWidth } = menu.getBoundingClientRect();
    Object.assign(menu.style, {
      position: "fixed", margin: "0", width: `${menuWidth}px`, left: `${left}px`,
      maxHeight: "calc(100dvh - 16px)", overflowY: "auto",
    });
    const field = menu.parentElement.getBoundingClientRect();
    const top = field.bottom + height + 12 > window.innerHeight ? field.top - height - 8 : field.bottom + 8;
    menu.style.top = `${Math.max(8, top)}px`;
    return;
  }
  const field = menu.parentElement.getBoundingClientRect();
  const below = window.innerHeight - field.bottom;
  if (below < height + 12 && field.top > below) {
    menu.style.top = "auto";
    menu.style.bottom = "calc(100% + 0.5rem)";
  }
}

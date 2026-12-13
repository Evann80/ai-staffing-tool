/** Fit the popup before focusing a search result or navigating to a taller month. */
export function positionMenu(menu: HTMLDivElement | null) {
  const field = menu?.parentElement;
  if (!menu || !field) return;
  const modal = !!menu.closest("dialog");
  const gap = 8;
  menu.style.maxHeight = "calc(100dvh - 16px)";
  menu.style.overflowY = "auto";

  const place = () => {
    const rect = field.getBoundingClientRect();
    const { width, height } = menu.getBoundingClientRect();
    // Open wide menus towards the centre of the form.
    const viewport = document.documentElement.clientWidth;
    const edge = rect.left + rect.width / 2 > viewport / 2 ? rect.right - width : rect.left;
    const left = Math.max(gap, Math.min(edge, viewport - width - gap));
    const below = window.innerHeight - rect.bottom;
    const above = below < height + 2 * gap && rect.top > below && rect.top + window.scrollY > height + gap;
    if (modal) {
      // A scrollable dialog clips an absolutely positioned menu.
      const top = above ? rect.top - height - gap : rect.bottom + gap;
      Object.assign(menu.style, {
        position: "fixed", width: `${width}px`, left: `${left}px`,
        top: `${Math.max(gap, Math.min(top, window.innerHeight - height - gap))}px`,
      });
    } else {
      menu.style.left = `${left - rect.left}px`;
      menu.style.top = above ? `${-height - gap}px` : "calc(100% + 8px)";
      const bounds = menu.getBoundingClientRect();
      if (bounds.top < gap) window.scrollBy(0, Math.floor(bounds.top) - gap);
      else if (bounds.bottom + gap > window.innerHeight) {
        window.scrollBy(0, Math.ceil(bounds.bottom) + gap - window.innerHeight);
      }
    }
  };

  place();
  const resize = new ResizeObserver(place);
  resize.observe(menu);
  window.addEventListener("resize", place);
  return () => {
    resize.disconnect();
    window.removeEventListener("resize", place);
  };
}

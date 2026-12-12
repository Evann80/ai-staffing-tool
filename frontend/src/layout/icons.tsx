/** The app's mark: five horizontal bands from yellow to red. Not the Mistral logo. */
export function BrandMark() {
  const bands = ["#FFD800", "#FFAF00", "#FF8205", "#FA500F", "#E10500"];
  return (
    <svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true">
      {bands.map((colour, index) => (
        <rect key={colour} y={index * 4.75} width="24" height="5" fill={colour} />
      ))}
    </svg>
  );
}

export function Sunrise() {
  return (
    <svg className="hidden h-[70px] w-24 shrink-0 lg:block" viewBox="0 0 96 70" fill="none" aria-hidden="true">
      <path d="M11 53H83M7 60H50M61 60H72" stroke="#e2bb8a" strokeWidth="2" />
      <path d="M18 48V38H76V48Z" fill="#fa500f" />
      <path d="M21 36V28H73V36Z" fill="#ff8205" />
      <path d="M27 26V19H67V26Z" fill="#ffaf00" />
      <path d="M36 17V12H58V17Z" fill="#ffd800" />
      <path d="M10 34l-6-2M19 18l-5-5M75 18l5-5M84 34l7-2M47 6V1" stroke="#f98930" strokeWidth="2.5" strokeLinecap="round" />
    </svg>
  );
}

const tones = {
  peach: "bg-[#ffe5cf] text-[#914018]",
  lilac: "bg-[#ebe7fb] text-[#60468c]",
  blue: "bg-[#e2ecfe] text-[#39598b]",
  green: "bg-[#deeee3] text-[#2d6549]",
};

export function Avatar({ name, tone, small }: { name: string; tone: keyof typeof tones; small?: boolean }) {
  const initials = name.trim().split(/\s+/).slice(0, 2).map((word) => word[0]).join("");
  return (
    <span aria-hidden="true" className={`grid shrink-0 place-items-center rounded-full font-semibold ${tones[tone]} ${small ? "size-7 text-[11px]" : "size-9 text-xs"}`}>
      {initials}
    </span>
  );
}

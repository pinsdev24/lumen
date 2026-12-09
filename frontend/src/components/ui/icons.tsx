import type { SVGProps } from "react";

/** A small, consistent icon set: 16px grid, 1.5px strokes, round caps. */
function Icon({ children, ...props }: SVGProps<SVGSVGElement>) {
  return (
    <svg
      width={16}
      height={16}
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.5}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
      {...props}
    >
      {children}
    </svg>
  );
}

type P = SVGProps<SVGSVGElement>;

export const ArrowUp = (p: P) => (
  <Icon {...p}>
    <path d="M8 12.5v-9M4 7.5l4-4 4 4" />
  </Icon>
);
export const ArrowLeft = (p: P) => (
  <Icon {...p}>
    <path d="M12.5 8h-9M7.5 4l-4 4 4 4" />
  </Icon>
);
export const ArrowUpRight = (p: P) => (
  <Icon {...p}>
    <path d="M5 11l6-6M6 5h5v5" />
  </Icon>
);
export const ChevronRight = (p: P) => (
  <Icon {...p}>
    <path d="M6.5 4l4 4-4 4" />
  </Icon>
);
export const ChevronLeft = (p: P) => (
  <Icon {...p}>
    <path d="M9.5 4l-4 4 4 4" />
  </Icon>
);
export const Refresh = (p: P) => (
  <Icon {...p}>
    <path d="M13 8a5 5 0 1 1-1.46-3.54M13 3v2.5h-2.5" />
  </Icon>
);
export const Check = (p: P) => (
  <Icon {...p}>
    <path d="M3.5 8.5l3 3 6-7" />
  </Icon>
);
export const FileText = (p: P) => (
  <Icon {...p}>
    <path d="M9 1.75H4.5a1 1 0 0 0-1 1v10.5a1 1 0 0 0 1 1h7a1 1 0 0 0 1-1V5.25L9 1.75Z" />
    <path d="M9 1.75v3.5h3.5M5.75 8.5h4.5M5.75 11h3" />
  </Icon>
);
export const Upload = (p: P) => (
  <Icon {...p}>
    <path d="M8 10.5V2.5M5 5.5l3-3 3 3M2.75 10v2.25a1 1 0 0 0 1 1h8.5a1 1 0 0 0 1-1V10" />
  </Icon>
);
export const Play = (p: P) => (
  <Icon {...p}>
    <path d="M5 3.25v9.5L12.5 8 5 3.25Z" />
  </Icon>
);

/** The Lumen mark: a lens with a ray of light passing through it. */
export function LumenMark({ size = 20 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 20 20" fill="none" aria-hidden>
      <rect width="20" height="20" rx="6" fill="currentColor" />
      <circle cx="10" cy="10" r="4.25" stroke="var(--background)" strokeWidth="1.5" />
      <path d="M3 10h3.5M13.5 10H17" stroke="var(--background)" strokeWidth="1.5" strokeLinecap="round" opacity="0.55" />
    </svg>
  );
}

/** Design tokens shared by web (Tailwind theme) and mobile (StyleSheet). Keep theme.css in sync. */
export const colors = {
  brand: "#74c69d", // light green: primary actions
  brandDark: "#4fae82",
  brandSoft: "#e3f6ea",
  accent: "#E9A23B", // ochre: highlights, campaigns
  danger: "#B5462B",
  dangerSoft: "#F8E3DD",
  warning: "#B7791F",
  warningSoft: "#FDF1DC",
  success: "#2F855A",
  ink: "#1B1F1D",
  muted: "#5D6762",
  line: "#DDE3E0",
  surface: "#FFFFFF",
  canvas: "#F6F8F7",
} as const;

export const radius = { sm: 6, md: 10, lg: 16 } as const;
export const spacing = { xs: 4, sm: 8, md: 12, lg: 16, xl: 24, xxl: 32 } as const;
export const font = { body: 16, small: 14, title: 22, hero: 28 } as const;

export type ColorName = keyof typeof colors;

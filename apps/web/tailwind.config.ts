import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      fontFamily: {
        sans: [
          "Inter",
          "ui-sans-serif",
          "system-ui",
          "-apple-system",
          "Segoe UI",
          "Roboto",
          "Helvetica Neue",
          "Arial",
          "sans-serif",
        ],
      },
      colors: {
        bg: "rgb(var(--sp-bg) / <alpha-value>)",
        surface: "rgb(var(--sp-surface) / <alpha-value>)",
        surface2: "rgb(var(--sp-surface2) / <alpha-value>)",
        line: "rgb(var(--sp-line) / <alpha-value>)",
        fg: "rgb(var(--sp-fg) / <alpha-value>)",
        muted: "rgb(var(--sp-muted) / <alpha-value>)",
        faint: "rgb(var(--sp-faint) / <alpha-value>)",
        primary: {
          DEFAULT: "rgb(var(--sp-primary) / <alpha-value>)",
          strong: "rgb(var(--sp-primary-strong) / <alpha-value>)",
          soft: "rgb(var(--sp-primary-soft) / <alpha-value>)",
        },
        primaryfg: "rgb(var(--sp-primary-fg) / <alpha-value>)",
        ringc: "rgb(var(--sp-ring) / <alpha-value>)",
        success: "rgb(var(--sp-success) / <alpha-value>)",
        successsoft: "rgb(var(--sp-success-soft) / <alpha-value>)",
        warning: "rgb(var(--sp-warning) / <alpha-value>)",
        warningsoft: "rgb(var(--sp-warning-soft) / <alpha-value>)",
        danger: "rgb(var(--sp-danger) / <alpha-value>)",
        dangersoft: "rgb(var(--sp-danger-soft) / <alpha-value>)",
      },
      boxShadow: {
        card: "var(--sp-card-shadow)",
        subtle: "var(--sp-shadow)",
      },
    },
  },
  plugins: [],
};

export default config;

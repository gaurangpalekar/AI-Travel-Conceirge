/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#0E1726",
        slate: {
          DEFAULT: "#55637A",
          muted: "#8794A8",
        },
        paper: "#E7EBF0",
        strip: "#F4F6F9",
        rule: "#D3DAE4",
        accent: {
          DEFAULT: "#2B4ACB",
          soft: "#E5E9FB",
        },
        signal: {
          red: "#C0392B",
          amber: "#C9800B",
          green: "#17795E",
          redSoft: "#FBE9E7",
          amberSoft: "#FDF1DF",
          greenSoft: "#E2F3ED",
        },
      },
      fontFamily: {
        display: ['"Space Grotesk"', "system-ui", "sans-serif"],
        sans: ['"Inter"', "system-ui", "sans-serif"],
        mono: ['"IBM Plex Mono"', "ui-monospace", "SFMono-Regular", "monospace"],
      },
      fontSize: {
        eyebrow: ["0.6875rem", { lineHeight: "1rem", letterSpacing: "0.14em" }],
      },
      boxShadow: {
        strip: "0 1px 0 0 #D3DAE4, 0 1px 3px -1px rgba(14, 23, 38, 0.12)",
        lift: "0 8px 24px -12px rgba(14, 23, 38, 0.35)",
      },
      keyframes: {
        slidein: {
          "0%": { opacity: "0", transform: "translateX(-10px)" },
          "100%": { opacity: "1", transform: "translateX(0)" },
        },
        pulsedot: {
          "0%, 100%": { opacity: "1" },
          "50%": { opacity: "0.25" },
        },
      },
      animation: {
        slidein: "slidein 160ms ease-out both",
        pulsedot: "pulsedot 1.2s ease-in-out infinite",
      },
    },
  },
  plugins: [],
};

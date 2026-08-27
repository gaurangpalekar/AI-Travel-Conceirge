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
        // Warmer surfaces, used only by the traveller-facing app so the two
        // interfaces feel related but never interchangeable.
        sand: "#F6F3EE",
        linen: "#FFFDFA",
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
        pass: "0 2px 3px -1px rgba(14, 23, 38, 0.08), 0 12px 32px -18px rgba(14, 23, 38, 0.45)",
      },
      keyframes: {
        rise: {
          "0%": { opacity: "0", transform: "translateY(8px)" },
          "100%": { opacity: "1", transform: "translateY(0)" },
        },
        slideover: {
          "0%": { opacity: "0", transform: "translateX(24px)" },
          "100%": { opacity: "1", transform: "translateX(0)" },
        },
        sweep: {
          "0%": { transform: "translateX(-100%)" },
          "100%": { transform: "translateX(300%)" },
        },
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
        rise: "rise 320ms cubic-bezier(0.16, 1, 0.3, 1) both",
        sweep: "sweep 1.6s ease-in-out infinite",
        slideover: "slideover 220ms cubic-bezier(0.16, 1, 0.3, 1) both",
        pulsedot: "pulsedot 1.2s ease-in-out infinite",
      },
    },
  },
  plugins: [],
};

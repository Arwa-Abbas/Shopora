import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        ink: "#16211c",
        moss: "#2f6b4f",
        mint: "#dcefe4",
        cream: "#f7f4ed",
        coral: "#d96b4b"
      },
      fontFamily: {
        sans: ["Arial", "Helvetica", "sans-serif"],
        display: ["Georgia", "Times New Roman", "serif"]
      },
      boxShadow: {
        panel: "0 18px 55px rgba(22, 33, 28, 0.08)"
      }
    }
  },
  plugins: []
};

export default config;

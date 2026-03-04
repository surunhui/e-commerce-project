/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        panel: "#0f1b2d",
        accent: "#00d4ff",
        ink: "#d6f1ff"
      },
      boxShadow: {
        glow: "0 0 0 1px rgba(0,212,255,0.25), 0 0 22px rgba(0,212,255,0.18)"
      }
    }
  },
  plugins: []
};

/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./src/**/*.{js,jsx,ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        background: "#0d1516",
        surface: "#192122",
        primary: "#00e5ff",
        error: "#ff4d4d",
        warning: "#ffd633",
        success: "#4dff88",
      },
    },
  },
  plugins: [],
};

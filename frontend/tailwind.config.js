/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: {
          950: "#0b0f14",
          900: "#111823",
          800: "#1a2432",
          700: "#263142",
          600: "#394a60",
          400: "#7c8ba1",
          200: "#cbd3dd",
        },
        accent: {
          600: "#2f6fed",
          500: "#4a7ff5",
          400: "#7aa2f8",
        },
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
      },
    },
  },
  plugins: [],
};

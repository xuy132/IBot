/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{vue,js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        // A股习惯配色：红涨绿跌
        up: '#ef4444',
        down: '#22c55e',
      },
    },
  },
  plugins: [],
};

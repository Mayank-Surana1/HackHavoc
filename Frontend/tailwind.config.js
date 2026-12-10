/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: { sans: ['Inter', 'ui-sans-serif', 'system-ui'] },
      colors: {
        ink: '#111827',
        muted: '#475569',
        line: '#cbd5e1',
        canvas: '#f8fafc',
        accent: '#1d4ed8',
      },
      boxShadow: { soft: '0 12px 30px rgba(24,33,47,.06)' },
    },
  },
  plugins: [],
}

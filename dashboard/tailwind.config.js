/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        primary: {
          DEFAULT: '#628141',
          50:  '#f0f5ea',
          100: '#d8e9c8',
          200: '#b8d69e',
          300: '#96c372',
          400: '#7aaa51',
          500: '#628141',
          600: '#527038',
          700: '#3f572a',
          800: '#2d3f1e',
          900: '#1a2611',
        },
        secondary: '#BCD9A2',
        accent:   '#6CA651',
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
        mono: ['JetBrains Mono', 'Fira Code', 'monospace'],
      },
      animation: {
        'fade-in':      'fadeIn 0.5s ease-out forwards',
        'slide-up':     'slideUp 0.4s ease-out forwards',
        'slide-in':     'slideIn 0.35s ease-out forwards',
        'glow-pulse':   'glowPulse 2.5s ease-in-out infinite',
        'status-blink': 'statusBlink 1.8s ease-in-out infinite',
        'float':        'float 3s ease-in-out infinite',
        'spin-slow':    'spin 8s linear infinite',
        'bar-grow':     'barGrow 0.9s ease-out forwards',
        'counter':      'counter 0.6s ease-out forwards',
        'ring-scale':   'ringScale 1.5s ease-out infinite',
      },
      keyframes: {
        fadeIn: {
          '0%':   { opacity: '0', transform: 'translateY(-10px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        slideUp: {
          '0%':   { opacity: '0', transform: 'translateY(22px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        slideIn: {
          '0%':   { opacity: '0', transform: 'translateX(-16px)' },
          '100%': { opacity: '1', transform: 'translateX(0)' },
        },
        glowPulse: {
          '0%, 100%': { boxShadow: '0 0 0 0 rgba(98,129,65,0.35)' },
          '50%':      { boxShadow: '0 0 0 10px rgba(98,129,65,0)' },
        },
        statusBlink: {
          '0%, 100%': { opacity: '1' },
          '50%':      { opacity: '0.35' },
        },
        float: {
          '0%, 100%': { transform: 'translateY(0)' },
          '50%':      { transform: 'translateY(-6px)' },
        },
        barGrow: {
          '0%':   { transform: 'scaleY(0)', transformOrigin: 'bottom' },
          '100%': { transform: 'scaleY(1)', transformOrigin: 'bottom' },
        },
        counter: {
          '0%':   { opacity: '0', transform: 'translateY(8px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        ringScale: {
          '0%':    { transform: 'scale(1)',   opacity: '0.6' },
          '100%':  { transform: 'scale(1.8)', opacity: '0' },
        },
      },
      boxShadow: {
        'glow-sm': '0 0 12px rgba(98,129,65,0.4)',
        'glow-md': '0 0 24px rgba(98,129,65,0.35)',
        'glow-lg': '0 0 48px rgba(98,129,65,0.25)',
      },
    },
  },
  plugins: [],
}

import type { Config } from 'tailwindcss';

export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
        serif: ['Lora', 'Georgia', 'serif'],
      },
      colors: {
        brand: {
          50: '#f4f4f5',
          900: '#18181b',
        },
        ink: {
          900: '#1F2933',
          700: '#2D3748',
          500: '#4A5568',
          400: '#6B7280',
          300: '#94A0AE',
        },
        paper: {
          50: '#FAF9F7',
          100: '#F4F2EE',
          200: '#E8E5DD',
        },
        sage: {
          300: '#B8CDB6',
          400: '#9DBA9C',
          500: '#7BA68C',
          600: '#5C8770',
        },
        teal: {
          500: '#2DA89D',
          600: '#258C82',
        },
        coral: {
          500: '#E07A5F',
          600: '#C8654C',
        },
      },
    },
  },
  plugins: [],
} satisfies Config;

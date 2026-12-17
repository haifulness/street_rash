import js from '@eslint/js';
import globals from 'globals';
import tseslint from 'typescript-eslint';

export default tseslint.config(
  {
    ignores: ['**/node_modules/**', '**/dist/**', '**/coverage/**'],
  },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  {
    rules: {
      '@typescript-eslint/no-unused-vars': [
        'error',
        { argsIgnorePattern: '^_', varsIgnorePattern: '^_' },
      ],
    },
  },
  { files: ['apps/client/**/*.ts'], languageOptions: { globals: globals.browser } },
  {
    files: [
      'apps/api/**/*.ts',
      'apps/client/vite.config.ts',
      '*.js',
      'assets/scripts/**/*.{mjs,ts}',
    ],
    languageOptions: { globals: globals.node },
  },
  {
    // The simulation must run headless (tests, future game server) and replay exactly from seed + inputs.
    files: ['packages/sim/**/*.ts', 'packages/shared/**/*.ts'],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            { group: ['three', 'three/*'], message: 'The sim must not depend on rendering.' },
            { group: ['react', 'react-dom', 'react/*'], message: 'The sim must not depend on UI.' },
          ],
        },
      ],
      'no-restricted-globals': [
        'error',
        ...[
          'window',
          'document',
          'navigator',
          'requestAnimationFrame',
          'localStorage',
          'performance',
        ].map((name) => ({
          name,
          message: 'The sim runs headless; pass data in through inputs instead.',
        })),
      ],
      'no-restricted-properties': [
        'error',
        {
          object: 'Math',
          property: 'random',
          message: 'Use the seeded Rng so races replay deterministically.',
        },
        {
          object: 'Date',
          property: 'now',
          message: 'Sim time is the tick count, not wall-clock time.',
        },
      ],
    },
  },
);

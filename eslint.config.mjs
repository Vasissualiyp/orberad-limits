// No imports: the check runs eslint from JS_TOOLS, which this tree cannot resolve packages from.
const message = 'Text reaches the page as text nodes only.';
const browser = [
  'window',
  'document',
  'console',
  'setTimeout',
  'clearTimeout',
  'setInterval',
  'clearInterval',
];
const readonly = (names) => Object.fromEntries(names.map((name) => [name, 'readonly']));

export default [
  { ignores: ['node_modules/**', '.venv*/**', 'test-results/**'] },
  {
    files: ['**/*.js', '**/*.mjs'],
    languageOptions: { ecmaVersion: 2022, sourceType: 'module', globals: readonly(browser) },
    rules: {
      'max-lines': ['error', { max: 600 }],
      'no-const-assign': 'error',
      'no-dupe-keys': 'error',
      'no-eval': 'error',
      'no-implied-eval': 'error',
      'no-new-func': 'error',
      'no-restricted-syntax': [
        'error',
        { selector: 'AssignmentExpression[left.property.name=/^(innerHTML|outerHTML)$/]', message },
        { selector: "CallExpression[callee.property.name='insertAdjacentHTML']", message },
      ],
      'no-undef': 'error',
      'no-unreachable': 'error',
      'no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
    },
  },
];

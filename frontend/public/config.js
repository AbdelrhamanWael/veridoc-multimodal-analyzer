// Where the backend lives. Empty means "same origin" (the backend serves this interface, or Vite proxies /api in development).
// A hosted copy of the interface overwrites this file with the address of its backend, e.g.
//   window.__VERIDOC_API__ = 'https://backend.example.com/api'
// Keeping it out of the build lets the address change without rebuilding.
window.__VERIDOC_API__ = ''

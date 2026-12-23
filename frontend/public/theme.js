// Runs before the first paint so the page never flashes in the wrong theme.
;(() => {
  let theme = null
  try {
    theme = localStorage.getItem('theme')
  } catch {}
  const dark = theme === 'dark' || (theme !== 'light' && matchMedia('(prefers-color-scheme: dark)').matches)
  document.documentElement.classList.toggle('dark', dark)
})()

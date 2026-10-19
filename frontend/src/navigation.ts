import type { MouseEvent } from 'react'

export function navigateTo(href: string) {
  window.history.pushState(null, '', href)
  window.dispatchEvent(new PopStateEvent('popstate'))
}

export function handleInternalNavigation(href: string) {
  return (event: MouseEvent<HTMLAnchorElement>) => {
    event.preventDefault()
    navigateTo(href)
  }
}

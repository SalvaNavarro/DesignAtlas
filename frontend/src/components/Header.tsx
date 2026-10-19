import { useEffect, useId, useState, type ReactNode } from 'react'
import { handleInternalNavigation } from '../navigation'
import { HamburgerButton } from './HamburgerButton'
import { SidebarMenu } from './SidebarMenu'
import './Header.css'

interface HeaderProps {
  onHomeNavigate?: () => void
  actions?: ReactNode
  meta?: ReactNode
  title?: ReactNode
  variant?: 'home' | 'standard' | 'detail'
}

export function Header({ actions, meta, title, onHomeNavigate, variant = 'standard' }: HeaderProps) {
  const applicationName = 'Design Atlas'
  const [menuIsOpen, setMenuIsOpen] = useState(false)
  const menuId = useId()
  const hasHeading = Boolean(title || actions || meta)

  useEffect(() => {
    if (!menuIsOpen) return undefined

    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'

    return () => {
      document.body.style.overflow = previousOverflow
    }
  }, [menuIsOpen])

  useEffect(() => {
    if (!menuIsOpen) return undefined

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setMenuIsOpen(false)
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [menuIsOpen])

  return (
    <header className={'header header--' + variant}>
      <div className='header__bar'>
        <div className='header__brand-row'>
          <HamburgerButton
            controls={menuId}
            open={menuIsOpen}
            onClick={() => setMenuIsOpen((current) => !current)}
          />

          <a
            className='header__brand-link'
            href='/'
            onClick={event => {
              handleInternalNavigation('/')(event)
              setMenuIsOpen(false)
              onHomeNavigate?.()
            }}
            aria-label={'Navigate to ' + applicationName + ' homepage'}
          >
            <span className='header__application-name'>{applicationName}</span>
          </a>
        </div>
      </div>
      <SidebarMenu id={menuId} open={menuIsOpen} onClose={() => setMenuIsOpen(false)} />
      {hasHeading ? (
        <div className='header__heading'>
          <div className='header__title-row'>
            {title ? <h1>{title}</h1> : null}
            {actions ? <div className='header__actions'>{actions}</div> : null}
          </div>
          {meta ? <div className='header__meta'>{meta}</div> : null}
        </div>
      ) : null}
    </header>
  )
}
